from deluge.core.core import Core as DelugeCore


class Network:
    def __init__(self, deluge_core: DelugeCore):
        self.deluge_core = deluge_core

    def get_listen_port(self) -> int:
        # The configured range does not identify the bound port in random mode.
        return self.deluge_core.get_listen_port()

    def set_listen_port(self, port: int) -> None:
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid listen port")
        self.deluge_core.set_config({"random_port": False, "listen_ports": [port, port]})
