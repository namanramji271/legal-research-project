# common_passwords.txt

Common passwords of 10 to 128 characters, lower-cased, sorted, one per line. `auth.py` refuses them
at sign-up (fix/security, audit S5); shorter ones are already refused by the 10-character minimum.
Existing accounts are not checked.

Built 2026-12-03 from two SecLists files (https://github.com/danielmiessler/SecLists, MIT License,
Copyright (c) 2018 Daniel Miessler), `Passwords/Common-Credentials/`:
- `100k-most-used-passwords-NCSC.txt` (the UK NCSC's list from Have I Been Pwned)
- `10k-most-common.txt`

Kept: printable-ASCII lines of 10 to 128 characters, lower-cased, duplicates removed.
