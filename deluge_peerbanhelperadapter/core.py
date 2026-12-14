# -*- coding: utf-8 -*-
# Copyright (C) 2024 azicen <chenjiazi2000@outlook.com>
#
# Basic plugin template created by the Deluge Team.
#
# This file is part of PeerBanHelperAdapter and is licensed under MIT license, or later,
# with the additional special exception to link portions of this program with
# the OpenSSL library. See LICENSE for more details.
from __future__ import unicode_literals

import logging
from ipaddress import ip_network
from time import monotonic, time
from uuid import uuid4

from deluge._libtorrent import lt
import deluge.component as component
from deluge.core.core import Core as DelugeCore
from deluge.core.torrentmanager import TorrentManager
import deluge.configmanager
from deluge.core.rpcserver import export
from deluge.common import decode_bytes
from deluge.plugins.pluginbase import CorePluginBase

from deluge_peerbanhelperadapter.entity.network import Network
from deluge_peerbanhelperadapter.model.network import NetworkData
from deluge_peerbanhelperadapter.model.stats import SessionStatus, PersistenceStatus, LT_STATUS_NAMES
from deluge_peerbanhelperadapter.model.torrent import ActiveTorrent, Peer

log = logging.getLogger(__name__)

CONF_KEY_BLOCKLIST = "blocklist"
CONF_KEY_HISTORY_STATUS = "history_status"
CONF_KEY_SESSION_STATUS = "session_status"

DEFAULT_PREFS = {
    CONF_KEY_BLOCKLIST: [],
    CONF_KEY_HISTORY_STATUS: {},
    CONF_KEY_SESSION_STATUS: {},
}


class Core(CorePluginBase):
    # deluge
    deluge_core: DelugeCore
    # 当前会话状态信息
    session_status: SessionStatus
    # 历史状态信息
    history_status: PersistenceStatus

    torrentmanager: TorrentManager

    def enable(self):
        log.debug("PeerBanHelperAdapter: Plugin enabled...")

        self.session_status = SessionStatus()

        deluge_core = component.get("Core")
        if not isinstance(deluge_core, DelugeCore):
            raise TypeError(f"Expected data to be of type Core, but got {type(deluge_core)}")
        self.deluge_core = deluge_core

        # 获取 libtorrent.session
        self.session = self.deluge_core.session

        # 获取 deluge.core.torrentmanager.TorrentManager 实例
        torrentmanager = component.get("TorrentManager")
        if not isinstance(torrentmanager, TorrentManager):
            raise TypeError(f"Expected data to be of type TorrentManager, but got {type(torrentmanager)}")
        self.torrentmanager = torrentmanager

        self.config = deluge.configmanager.ConfigManager(
            "peerbanhelper_adapter.conf", DEFAULT_PREFS
        )

        self.history_status = PersistenceStatus(**self.config[CONF_KEY_HISTORY_STATUS])
        saved = self.config[CONF_KEY_SESSION_STATUS]
        # Disabling a plugin doesn't reset libtorrent's cumulative session counters.
        if saved and getattr(deluge_core, "_pbh_session", None) is not self.session:
            self.history_status += PersistenceStatus(**saved)
            self.config[CONF_KEY_HISTORY_STATUS] = self.history_status.persistence_dist()
            self.config[CONF_KEY_SESSION_STATUS] = {}
            self.config.save()
        deluge_core._pbh_session = self.session
        self.last_save = monotonic()
        self.last_sample = None

        self.original_filter = self.session.get_ip_filter()
        self.blocklist = set()
        self.replace_blocklist(self.config[CONF_KEY_BLOCKLIST])

    def disable(self):
        self.session.set_ip_filter(self.original_filter)
        self._save_session()

    def _save_session(self):
        if self.last_sample is not None:
            self.config[CONF_KEY_SESSION_STATUS] = self.session_status.persistence_dist()
        self.config.save()
        self.last_save = monotonic()

    def update(self):
        pass

    @export
    def set_config(self, config):
        """Sets the config dictionary"""
        if CONF_KEY_BLOCKLIST in config:
            self.replace_blocklist(config[CONF_KEY_BLOCKLIST])
        self.config.save()

    @export
    def get_config(self):
        """Returns the config dictionary"""
        status = {}
        status[CONF_KEY_BLOCKLIST] = sorted(self.blocklist)
        return status

    @export
    def get_network_config(self):
        """获取网络配置"""
        network = Network(self.deluge_core)
        out = NetworkData(
            listen_port=network.get_listen_port()
        )
        return out.dist()

    @export
    def set_network_config(self, config):
        """设置网络配置"""
        data = NetworkData(**config)
        network = Network(self.deluge_core)
        network.set_listen_port(data.listen_port)
        return {}

    @export
    def get_active_torrents_info(self):
        """Include connected but idle peers so PBH can monitor idle connections."""
        return self._torrents(active_only=True)

    @export
    def get_torrents_info(self):
        """Include paused torrents for Tracker management, without fetching peers."""
        return self._torrents(active_only=False)

    def _torrents(self, active_only):
        result = []
        for torrent_id, torrent in list(self.torrentmanager.torrents.items()):
            handle = torrent.handle
            try:
                status = handle.status()
                if active_only and (status.paused or not status.num_peers):
                    continue
                info = handle.torrent_file() if status.has_metadata else None
                if active_only and not info:
                    # The private flag is unknown until magnet metadata arrives.
                    continue
                snapshot = ActiveTorrent(
                    id=torrent_id,
                    name=torrent.get_name(),
                    info_hash=torrent_id,
                    progress=torrent.get_progress(),
                    size=info.total_size() if info else 0,
                    priv=info.priv() if info else False,
                    completed_size=status.total_done,
                    upload_payload_rate=status.upload_payload_rate,
                    download_payload_rate=status.download_payload_rate,
                )
                if active_only:
                    snapshot.peers = self._peers(handle)
                result.append(snapshot.dist())
            except RuntimeError:
                if handle.is_valid():
                    raise
                log.debug("Torrent %s removed during snapshot", torrent_id)
        return result

    @staticmethod
    def _peers(handle):
        peers = []
        for lt_peer in handle.get_peer_info():
            # 必须排除半连接状态节点，否则可能进入等待阻塞
            if lt_peer.flags & lt_peer.connecting or lt_peer.flags & lt_peer.handshake:
                continue
            try:
                client_name = decode_bytes(lt_peer.client)
            except UnicodeDecodeError:
                client_name = "unknown"

            peer = Peer(
                ip=lt_peer.ip[0],
                port=lt_peer.ip[1],
                peer_id=str(lt_peer.pid),
                client_name=client_name,
                up_speed=lt_peer.up_speed,
                down_speed=lt_peer.down_speed,
                payload_up_speed=lt_peer.payload_up_speed,
                payload_down_speed=lt_peer.payload_down_speed,
                total_upload=lt_peer.total_upload,
                total_download=lt_peer.total_download,
                progress=lt_peer.progress * 100,
                flags=lt_peer.flags,
                source=lt_peer.source,
                local_endpoint_ip=lt_peer.local_endpoint[0],
                local_endpoint_port=lt_peer.local_endpoint[1],
                queue_bytes=lt_peer.queue_bytes,
                request_timeout=lt_peer.request_timeout,
                num_hashfails=lt_peer.num_hashfails,
                download_queue_length=lt_peer.download_queue_length,
                upload_queue_length=lt_peer.upload_queue_length,
                failcount=lt_peer.failcount,
                downloading_block_index=lt_peer.downloading_block_index,
                downloading_progress=lt_peer.downloading_progress,
                downloading_total=lt_peer.downloading_total,
                connection_type=int(lt_peer.connection_type),
                send_quota=lt_peer.send_quota,
                receive_quota=lt_peer.receive_quota,
                rtt=lt_peer.rtt,
                num_pieces=lt_peer.num_pieces,
                download_rate_peak=lt_peer.download_rate_peak,
                upload_rate_peak=lt_peer.upload_rate_peak,
                progress_ppm=getattr(lt_peer, "progress_ppm", round(lt_peer.progress * 1_000_000)),
            )

            peers.append(peer)

        return peers

    @export
    def get_blocklist(self):
        """目前被封禁的所有 IP 列表"""
        result = {
            "size": len(self.blocklist),
            "ips": sorted(self.blocklist),
        }
        return result

    @staticmethod
    def _normalize(ips):
        rules = set()
        for ip in ips:
            if not isinstance(ip, str) or "%" in ip:
                raise ValueError("Expected an IP address or CIDR")
            net = ip_network(ip, strict=False)
            rules.add(str(net.network_address) if net.num_addresses == 1 else str(net))
        return rules

    def _apply(self, rules, incremental=False):
        if incremental:
            ip_filter = self.session.get_ip_filter()
            changed = rules - self.blocklist
        else:
            # Reapply pre-existing rules, then all remaining PBH entries. An
            # allow rule for a removed subnet could punch holes in a wider ban.
            ip_filter = lt.ip_filter()
            for family in self.original_filter.export_filter():
                for first, last in family:
                    flags = self.original_filter.access(first)
                    if flags:
                        ip_filter.add_rule(first, last, flags)
            changed = rules
        for rule in changed:
            net = ip_network(rule)
            ip_filter.add_rule(str(net.network_address), str(net.broadcast_address), 1)

        self.session.set_ip_filter(ip_filter)
        self.blocklist = rules
        self.revision = uuid4().hex
        self.config[CONF_KEY_BLOCKLIST] = sorted(rules)
        return {"revision": self.revision}

    @export
    def replace_blocklist(self, ips):
        return self._apply(self._normalize(ips))

    @export
    def update_blocklist(self, added, removed, revision=None):
        """Apply a single atomic delta. Additions win when entries overlap."""
        if revision is not None and revision != self.revision:
            return {"stale": True}
        pending = (self.blocklist - self._normalize(removed)) | self._normalize(added)
        if pending == self.blocklist:
            return {"revision": self.revision}
        return self._apply(pending, incremental=self.blocklist <= pending)

    @export
    def ban_ips(self, ips):
        return self.update_blocklist(ips, [])

    @export
    def unban_ips(self, ips):
        return self.update_blocklist([], ips)

    @export
    def get_history_status(self):
        return self.history_status.dist()

    @export
    def get_session_totals(self):
        """获取会话统计信息"""

        stats = self.deluge_core.get_session_status(LT_STATUS_NAMES)
        # A session may not have published its first stats alert yet.
        if "net.recv_payload_bytes" not in stats or "net.sent_payload_bytes" not in stats:
            raise RuntimeError("Session statistics unavailable")
        now = monotonic()
        interval = now - self.last_sample if self.last_sample is not None else 0
        self.session_status.update_counters(stats, interval)
        self.session_status.stats_last_timestamp = int(time())
        self.last_sample = now
        if now - self.last_save >= 1800:
            self._save_session()

        status = SessionStatus(**self.session_status.dist())
        return (status + self.history_status).dist()
