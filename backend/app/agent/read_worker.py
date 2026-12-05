"""Child process of the read stage: reads the image at argv[1], writes the pickled reading.

Further arguments are the lines of writing the user called notes, set aside by the reader.
"""

import pickle
import sys

from app.reader import load_image, read_sketch


def main() -> None:
    notes = [int(i) for i in sys.argv[2:]]
    reading = read_sketch(load_image(sys.argv[1]), notes=notes)
    sys.stdout.buffer.write(pickle.dumps(reading))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
