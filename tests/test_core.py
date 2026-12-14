import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from deluge._libtorrent import lt
from deluge_peerbanhelperadapter.core import Core
from deluge_peerbanhelperadapter.entity.network import Network
from deluge_peerbanhelperadapter.model.stats import PersistenceStatus, SessionStatus


class StandaloneCore(Core):
    def __del__(self):
        # These tests do not register a Deluge RPC server.
        pass


class AdapterTest(unittest.TestCase):
    def setUp(self):
        self.plugin = object.__new__(StandaloneCore)
        self.plugin.config = {}
        self.plugin.session = Mock()
        self.plugin.original_filter = lt.ip_filter()
        self.plugin.original_filter.add_rule("192.0.2.9", "192.0.2.9", 1)
        self.plugin.session.set_ip_filter.side_effect = self.apply_filter

    def apply_filter(self, value):
        self.plugin.session.get_ip_filter.return_value = value

    def test_delta_preserves_overlapping_ranges_and_external_rules(self):
        plugin = self.plugin
        rev = plugin.replace_blocklist(["198.51.100.1/24", "2001:db8::/64"])["revision"]
        plugin.update_blocklist(["198.51.100.5", "2001:db8::10"], [], rev)
        self.assertEqual({"stale": True}, plugin.update_blocklist([], ["198.51.100.0/24"], rev))
        plugin.unban_ips(["198.51.100.5", "2001:db8::/64"])
        access = plugin.session.get_ip_filter().access
        self.assertEqual(1, access("198.51.100.5"))
        self.assertEqual(1, access("2001:db8::10"))
        self.assertEqual(0, access("2001:db8::11"))
        self.assertEqual(1, access("192.0.2.9"))
        self.assertEqual(["198.51.100.0/24", "2001:db8::10"], plugin.config["blocklist"])
        plugin.replace_blocklist([])
        self.assertEqual(1, plugin.session.get_ip_filter().access("192.0.2.9"))
        self.assertEqual(0, plugin.session.get_ip_filter().access("198.51.100.5"))

    def test_rejected_update_does_not_commit(self):
        plugin = self.plugin
        plugin.replace_blocklist(["192.0.2.1"])
        rev = plugin.revision
        with self.assertRaises(ValueError):
            plugin.update_blocklist(["invalid"], ["192.0.2.1"])
        plugin.session.set_ip_filter.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            plugin.replace_blocklist([])
        self.assertEqual(["192.0.2.1"], plugin.get_config()["blocklist"])
        self.assertEqual(rev, plugin.revision)

    def test_active_idle_and_metadata_pending(self):
        torrent = Mock()
        torrent.get_name.return_value = "example"
        torrent.get_progress.return_value = 100.0
        handle = torrent.handle
        handle.status.return_value = SimpleNamespace(
            paused=False, num_peers=1, has_metadata=True, total_done=17,
            upload_payload_rate=0, download_payload_rate=0,
        )
        handle.torrent_file.return_value.total_size.return_value = 17
        handle.torrent_file.return_value.priv.return_value = True
        handle.get_peer_info.return_value = []
        self.plugin.torrentmanager = SimpleNamespace(torrents={"hash": torrent})
        result = self.plugin.get_active_torrents_info()[0]
        self.assertEqual(17, result["completed_size"])
        self.assertTrue(result["priv"])
        handle.status.return_value.has_metadata = False
        self.assertEqual([], self.plugin.get_active_torrents_info())
        self.assertEqual(0, self.plugin.get_torrents_info()[0]["size"])
        handle.status.return_value.paused = True
        self.assertEqual([], self.plugin.get_active_torrents_info())
        handle.get_peer_info.assert_called_once()

    def test_totals_use_current_sample_without_readding_history(self):
        plugin = self.plugin
        plugin.session_status = SessionStatus()
        plugin.history_status = PersistenceStatus(total_payload_download=17)
        plugin.last_save = 0
        plugin.last_sample = None
        plugin.config = MagicMock()
        plugin.deluge_core = Mock()
        stats = {"net.recv_payload_bytes": 123, "net.sent_payload_bytes": 456}
        plugin.deluge_core.get_session_status.return_value = stats
        with patch("deluge_peerbanhelperadapter.core.monotonic", side_effect=[1799, 1801, 1801]):
            self.assertEqual(140, plugin.get_session_totals()["total_payload_download"])
            stats["net.recv_payload_bytes"] = 133
            plugin.config.save.assert_not_called()
            result = plugin.get_session_totals()
            self.assertEqual(150, result["total_payload_download"])
            self.assertEqual(5, result["payload_download_rate"])
            plugin.config.save.assert_called_once()

    def test_port_uses_active_listener(self):
        core = Mock()
        core.get_listen_port.return_value = 60000
        network = Network(core)
        self.assertEqual(60000, network.get_listen_port())
        for invalid in (0, -1, 65536, True, "1234"):
            with self.assertRaises(ValueError):
                network.set_listen_port(invalid)
        network.set_listen_port(4567)
        core.set_config.assert_called_once_with({"random_port": False, "listen_ports": [4567, 4567]})
