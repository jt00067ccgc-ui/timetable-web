import json
import sys

from io_utils import extract_room_types


def main():
    if len(sys.argv) < 2:
        raise ValueError('Provide at least one schedule Excel file.')
    print(json.dumps(extract_room_types(sys.argv[1:]), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False))
        sys.exit(1)
