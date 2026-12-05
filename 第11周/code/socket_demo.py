"""Check TCP framing and listener lifetime on IPv4 loopback only."""
import platform
import socket


def receive_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError("peer closed before the requested bytes arrived")
        print(f"recv -> {chunk!r}")
        data.extend(chunk)
    return bytes(data)


def complete_lines(buffer):
    lines = []
    while b"\n" in buffer:
        line, _, remaining = buffer.partition(b"\n")
        lines.append(line)
        buffer[:] = remaining
    return lines


def main():
    print(f"{platform.platform()} | Python {platform.python_version()}")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.settimeout(3)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        address = listener.getsockname()
        print(f"listener={address}")
        with socket.create_connection(address, timeout=3) as client_a:
            session_a, _ = listener.accept()
            with session_a:
                session_a.settimeout(3)
                print(f"listener_fd={listener.fileno()} session_a_fd={session_a.fileno()}")
                client_a.sendall(b"Hello\nBye\n")
                buffer = bytearray(receive_exact(session_a, 3))
                lines = complete_lines(buffer)
                print(f"step 1: lines={lines!r} pending={bytes(buffer)!r}")
                assert lines == [] and buffer == b"Hel"
                buffer.extend(receive_exact(session_a, 7))
                lines = complete_lines(buffer)
                print(f"step 2: lines={lines!r} pending={bytes(buffer)!r}")
                assert lines == [b"Hello", b"Bye"] and not buffer
                print("tcp_framing: PASS")
            eof = client_a.recv(1)
            print(f"client_a_after_session_close={eof!r}")
            assert eof == b""
        with socket.create_connection(address, timeout=3) as client_b:
            session_b, _ = listener.accept()
            with session_b:
                print(f"same_listener_fd={listener.fileno()} session_b_accepted")
                session_b.sendall(b"OK\n")
                assert receive_exact(client_b, 3) == b"OK\n"
                print("listener_stays_open: PASS")


if __name__ == "__main__":
    main()
