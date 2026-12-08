Messages as the X-Haven server sends them, framed with `S3nD:` and `[EOM]`.

- `empty_server.txt`: captured from the X-Haven 1.14.4 server on the Pi with no game loaded, in reply to `init`.
- `combat_server.txt`: a combat in round 3, written by hand to match X-Haven 1.14.4's `toJson` methods
  (`lib/Resource/state/*.dart`). Replace it with a real capture from a game when there is one.
