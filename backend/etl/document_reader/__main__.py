"""Single request per child, no parser diagnostics on the protocol stream."""

import os
import subprocess
import sys

from etl.document_file import FILE_LIMIT
from etl.document_reader.pipeline import read_document


def main() -> int:
    with os.fdopen(os.dup(1), "wb") as output:
        os.dup2(2, 1)
        try:
            result = read_document(sys.stdin.buffer.read(FILE_LIMIT + 1))
        except subprocess.TimeoutExpired:
            return 124
        output.write(result.model_dump_json().encode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
