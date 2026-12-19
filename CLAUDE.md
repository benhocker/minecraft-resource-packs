# Working in this repo

Minecraft Java resource packs. One pack per `packs/<id>/`, one JSON module per mod in `packs/<id>/modules/`.
Never commit Mojang or mod art: textures are generated at build time from the jars installed on this machine.

## After every change

1. Run the tests: `python3 -m unittest discover -s tests -t .`
2. Rebuild and install: `python3 -m mcpack.build <pack> --install` (Ben tests in game with F3+T).
3. Commit, then push to `main` without asking. Ben uses `git revert` if he doesn't like a change.
   Never force-push or rewrite history without asking.

## Asking Ben questions

When you need Ben's input on a plan, design or change, use the `mattpocock-skills:grilling` skill:
ask one question at a time, each with your recommended answer, instead of sending a list of questions.
