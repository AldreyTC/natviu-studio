# Contributing

Thanks for helping. Natviu Studio is a volunteer, open-source project for birders.

## Before you start

- Read the [roadmap](ROADMAP.md) and the [decisions](docs/decisions.md). Open an issue to discuss
  anything large before writing code.
- Keep the [ground rules](README.md#ground-rules): nothing is deleted, nothing moves without the
  user's OK, every move can be undone, `.xmp` files the program did not create are never touched,
  dates come from inside the file.
- Behaviour that a birder may want to tune belongs in `regras/*.yaml`, with a comment explaining
  why, not hard-coded.
- Everything mechanical runs locally in Python. No paid service or cloud account may be required.

## Privacy

Never commit real photos, `MyEBirdData.csv` exports, expedition sheets, guide names or paths that
reveal someone's home or archive. `.gitignore` blocks the common cases, but check your diff.

## Code

- Python 3.9 or newer. Keep dependencies few and with licences compatible with GPL-3.0.
- The code base is being translated from Portuguese to English. New code and comments: English.
- Test with copies of your photos, never with your only archive.

## Pull requests

- One topic per pull request, with a short description of what changed and how you tested it.
- By contributing you agree that your contribution is licensed under [GPL-3.0](LICENSE).

## Contact

contato@natviu.org
