# AGENTS.md — rules for every coding agent (Claude Code, Antigravity)

1. Read `docs/` before changing code (decisions: `docs/decisions.md`). Ask when a design point is
   unclear; do not guess numbers.
2. All values live in `config/config.json`; never in code. Secrets live only in `.env.*`, never logged,
   never committed, never sent to a server. No passwords anywhere; SSH uses a key file whose path is
   in the PC's local config only.
3. The PC only reads from the Pi; it never writes or deletes there. Photos are never deleted anywhere.
   One exception: the calibration workflow may write to the Pi only as listed in
   `.agents/rules/calibration.md`. The PC never deletes on the Pi.
4. Pins (step-1 wiring, `docs/wiring.md`): the lamp is switched by the relay on GPIO17, as a fixed
   schedule rule in `led_switch.py`; the tilt servos use hardware PWM on GPIO18 and GPIO19; the
   rail uses GPIO22 and GPIO16 (L9110S); the ultrasonic sensor GPIO5/6. Only the `pi/hw` drivers
   touch these pins (the owner's bench tool `pi.hw_check` goes through them). LED tilt (bars 1
   and 3) and bridge moves go through `pi/hw/interlock.py`; every capture routine parks the
   bridge at `motion.park_x_mm`, also after an error.
5. Analysis code is "photos in, numbers out", host-independent; every result records model version,
   calib id and config hash.
6. Detector calls only through `homefarm_analysis/detect.py`. Tomato weights only on tomato pots.
   (`scan/pots.py` holds only a non-model placeholder pot detector; a model goes through detect.py.)
7. Heights are `estimate` values; never present them or the grade table as validated.
8. One module at a time; each must pass its test before the next. Python 3.11, pathlib, LF endings.
9. No 3D reconstruction, no extra features, no remote push, no Pi access unless the task says so.
   No LLM agent (`deferred/` is out of scope; do not import from it).
10. Reply to the owner in short Korean; write code, comments and docs in English.
