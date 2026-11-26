"""Child process of the read stage: reads the image at argv[1], writes the pickled reading."""

import pickle
import sys

from app.reader import load_image, read_sketch


def main() -> None:
    reading = read_sketch(load_image(sys.argv[1]))
    sys.stdout.buffer.write(pickle.dumps(reading))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
