"""Entry point to start the B/S Electronic Document Exchange System."""
import argparse

from src.config import DEFAULT_HOST, DEFAULT_PORT
from src.server import run_server


def main() -> None:
    parser = argparse.ArgumentParser(description="商用密码电子公文交换系统 (实验四)")
    parser.add_argument("--host", default=DEFAULT_HOST, help="监听地址")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
