import base64


def encode_base64(file_path: str) -> str:
    with open(file_path, "rb") as file:
        return base64.b64encode(file.read()).decode("utf-8")


def decode_base64(base64_str: str) -> bytes:
    return base64.b64decode(base64_str)
