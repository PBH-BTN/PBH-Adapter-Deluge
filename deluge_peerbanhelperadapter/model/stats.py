from dataclasses import dataclass, asdict, field, fields
from datetime import datetime

from deluge_peerbanhelperadapter.model.base import BaseModel

LT_STATUS_NAMES = [
    "net.sent_payload_bytes",
    "net.sent_bytes",
    "net.sent_ip_overhead_bytes",
    "net.sent_tracker_bytes",
    "net.recv_payload_bytes",
    "net.recv_bytes",
    "net.recv_ip_overhead_bytes",
    "net.recv_tracker_bytes",
    "net.recv_redundant_bytes",
    "net.recv_failed_bytes",
    "dht.dht_bytes_in",
    "dht.dht_bytes_out",
    "dht.dht_nodes",
    "peer.num_peers_up_disk",
    "peer.num_peers_down_disk",
    "peer.num_peers_connected",
]


@dataclass
class PersistenceStatus(BaseModel):
    # 最后统计时间戳
    stats_last_timestamp: int = field(default_factory=lambda: int(datetime.now().timestamp()))

    # 接收的有效载荷字节数(recv_payload_bytes)
    total_payload_download: int = 0

    # 发送的有效载荷字节(sent_payload_bytes)
    total_payload_upload: int = 0

    # 接收IP开销字节(recv_ip_overhead_bytes)
    ip_overhead_download: int = 0

    # 发送IP开销字节(sent_ip_overhead_bytes)
    ip_overhead_upload: int = 0

    # 接收追踪器字节(recv_tracker_bytes)
    tracker_download: int = 0

    # 发送追踪器字节(sent_tracker_bytes)
    tracker_upload: int = 0

    # DHT 接收字节(dht_bytes_in)
    dht_download: int = 0

    # DHT 发送字节(dht_bytes_out)
    dht_upload: int = 0

    # 总丢弃字节(重复下载丢弃字节数 + 哈希校验失败丢弃字节数)
    # recv_redundant_bytes + recv_failed_bytes
    total_wasted: int = 0

    # 总下载量
    total_download: int = 0

    # 总上传量
    total_upload: int = 0

    def __add__(self, other):
        if not isinstance(other, PersistenceStatus):
            return NotImplemented
        result = type(self)(**self.dist())
        for key in _persistence_fields - {"stats_last_timestamp"}:
            setattr(result, key, getattr(self, key) + getattr(other, key))
        return result

    def persistence_dist(self) -> dict:
        return asdict(self)


_persistence_fields = {field.name for field in fields(PersistenceStatus)}


@dataclass
class SessionStatus(PersistenceStatus):
    # 有效载荷下载速率
    payload_download_rate: int = 0

    # 有效载荷上传速率
    payload_upload_rate: int = 0

    # 下载速率
    download_rate: int = 0

    # 上传速率
    upload_rate: int = 0

    # IP 开销下载速率
    ip_overhead_download_rate: int = 0

    # IP 开销上传速率
    ip_overhead_upload_rate: int = 0

    # DHT 下载速率
    dht_download_rate: int = 0

    # DHT 上传速率
    dht_upload_rate: int = 0

    # Tracker 下载速率
    tracker_download_rate: int = 0

    # Tracker 上传速率
    tracker_upload_rate: int = 0

    # DHT 路由表中的节点数量
    dht_nodes: int = 0

    # 上传磁盘对等点数量(num_peers_up_disk)
    disk_read_queue: int = 0

    # 下载磁盘对等点数量(num_peers_down_disk)
    disk_write_queue: int = 0

    # 已连接的对等方数量(num_peers_connected)
    peers_count: int = 0

    def update_counters(self, stats, interval):
        def counter(field, rate, value):
            previous = getattr(self, field)
            setattr(self, rate, max(0, value - previous) / interval if interval > 0 else 0)
            setattr(self, field, value)

        for direction, prefix, dht in (("download", "recv", "in"), ("upload", "sent", "out")):
            key = "net." + prefix
            overhead = stats.get(key + "_ip_overhead_bytes", 0)
            counter("total_" + direction, direction + "_rate", stats.get(key + "_bytes", 0) + overhead)
            counter("total_payload_" + direction, "payload_" + direction + "_rate", stats[key + "_payload_bytes"])
            counter("ip_overhead_" + direction, "ip_overhead_" + direction + "_rate", overhead)
            counter("tracker_" + direction, "tracker_" + direction + "_rate", stats.get(key + "_tracker_bytes", 0))
            counter("dht_" + direction, "dht_" + direction + "_rate", stats.get("dht.dht_bytes_" + dht, 0))

        self.total_wasted = stats.get("net.recv_redundant_bytes", 0) + stats.get("net.recv_failed_bytes", 0)
        self.dht_nodes = stats.get("dht.dht_nodes", 0)
        self.disk_read_queue = stats.get("peer.num_peers_up_disk", 0)
        self.disk_write_queue = stats.get("peer.num_peers_down_disk", 0)
        self.peers_count = stats.get("peer.num_peers_connected", 0)

    def persistence_dist(self) -> dict:
        dist = asdict(self)
        return {field: dist[field] for field in _persistence_fields}
