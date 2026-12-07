# TODO before Pi deploy

- [ ] `pi/config_loader.py`: `config.last_good.json` fallback — on invalid config keep using the
      last valid copy and raise an alert (now it only fails with an error list).
- [x] `pi/main.py`: hardware selection by `runtime.mode` — `"pi"` -> `pi/hw/real.py`,
      `"pc_sim"` -> no hardware (2026-11-21; sensor step only, capture still a TODO).
- [ ] Step-1 hardware: fill the `to_measure` keys with `python -m pi.hw_check` (docs/pi_setup_hw.md).
- [x] Deploy kit: `pi/deploy/` (setup.sh, apt-packages.txt, config_txt_lines.txt, DEPLOY.md,
      make_pi_config.py, crontab_lines.py) (2026-11-22). The owner runs it (DEPLOY.md).
- [x] Camera capture: `pi.hw.real.UsbCamera`, `pi.capture.capture_all` (2026-11-22).
- [ ] Owner: run `calib.find_cameras` and report whether 1280 x 800 MJPG is offered (D43).
- [ ] Owner: decide the step-1-unused Pi packages in `requirements-pi.txt` (keep or remove).
- [ ] SD-card clean-up on the Pi: not decided (nothing is ever deleted there).
- [ ] `setup.sh` links `app/data` and `app/logs`: checked with `bash -n` and a dry run on the PC up
      to the link step (Windows cannot make the links); first real run is on the Pi.
