"""No test waits for a service elsewhere: `no_network` in conftest.py answers for the network."""

import socket
import urllib.error
import urllib.request

import pytest


def test_a_service_elsewhere_is_refused_at_once():
    with pytest.raises(urllib.error.URLError, match="without a network"):
        urllib.request.urlopen("http://api.crossref.org/works", timeout=5)


def test_names_resolve_without_asking_anyone():
    assert {info[4][0] for info in socket.getaddrinfo("no-such-name.example.org", 443)} == {"93.184.215.14"}
    with pytest.raises(socket.gaierror):
        socket.getaddrinfo("no-such-name.invalid", 443)


def test_a_server_on_this_computer_can_be_reached():
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(("localhost", server.getsockname()[1]), timeout=5) as client:
            assert client.getpeername()[0] == "127.0.0.1"
