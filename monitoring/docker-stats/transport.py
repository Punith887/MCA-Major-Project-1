"""Bounded HTTP over Unix sockets; no TCP Docker transport."""
import http.client
import json
import socket

MAX_RESPONSE = 2 * 1024 * 1024


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout=2):
        super().__init__("localhost", timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def request(path, endpoint):
    connection = UnixConnection(path)
    try:
        connection.request("GET", endpoint, headers={"Connection": "close"})
        response = connection.getresponse()
        data = response.read(MAX_RESPONSE + 1)
        if response.status != 200 or len(data) > MAX_RESPONSE:
            raise ValueError("Upstream response rejected")
        return json.loads(data)
    finally:
        connection.close()
