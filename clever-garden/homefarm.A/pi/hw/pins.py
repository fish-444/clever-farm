"""GPIO pin check for the step-1 wiring (D31).

Purpose: refuse a config whose pins collide before any driver touches them.
Input: the full config. Every pin key is optional here (a missing block is skipped).
Output: `gpio_uses(config)` -> {dotted key: BCM GPIO}; `pin_errors(config)` -> list of messages,
  empty when the pins are fine. pi/config_loader.py turns the messages into a ConfigError.
Rules: a GPIO used by two keys; a GPIO on I2C1 (GPIO2, GPIO3) or on the I2C3 bus pins
  (`sensors.aht_lower.gpio_sda` / `gpio_scl`); the two servo GPIOs not on hardware PWM or both
  on the same PWM channel (PWM0 = GPIO12 or GPIO18, PWM1 = GPIO13 or GPIO19); a configured
  `led_tilt.servo.pwm_channel` that does not match its GPIO.
"""

from __future__ import annotations

# Fixed by the Pi 4 SoC, not by this build.
I2C1_PINS = {2: "I2C1 SDA", 3: "I2C1 SCL"}
HW_PWM_CHANNEL = {12: 0, 18: 0, 13: 1, 19: 1}

GPIO_KEYS = [
    "led.relay.in1_gpio",
    "led.relay.in2_gpio",
    "led_tilt.servo.gpio.led1",
    "led_tilt.servo.gpio.led3",
    "motion.dc.in_a_gpio",
    "motion.dc.in_b_gpio",
    "water_level.ultrasonic.trig_gpio",
    "water_level.ultrasonic.echo_gpio",
]
I2C3_KEYS = ["sensors.aht_lower.gpio_sda", "sensors.aht_lower.gpio_scl"]
SERVO_BARS = ["led1", "led3"]


def _get(config: dict, dotted: str) -> object:
    node: object = config
    for part in dotted.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def gpio_uses(config: dict) -> dict[str, int]:
    """Every configured driver GPIO (not the I2C3 bus pins), by dotted key."""
    return {key: value for key in GPIO_KEYS if isinstance(value := _get(config, key), int)}


def pin_errors(config: dict) -> list[str]:
    uses = gpio_uses(config)
    errors = []
    by_pin: dict[int, list[str]] = {}
    for key, pin in uses.items():
        by_pin.setdefault(pin, []).append(key)
    for pin, keys in sorted(by_pin.items()):
        if len(keys) > 1:
            errors.append(f"GPIO{pin} used twice: {', '.join(keys)}")
    i2c3 = {pin: key for key in I2C3_KEYS if isinstance(pin := _get(config, key), int)}
    for key, pin in uses.items():
        if pin in I2C1_PINS:
            errors.append(f"{key} = GPIO{pin} collides with {I2C1_PINS[pin]}")
        if pin in i2c3:
            errors.append(f"{key} = GPIO{pin} collides with I2C3 ({i2c3[pin]})")
    servo = {bar: uses.get(f"led_tilt.servo.gpio.{bar}") for bar in SERVO_BARS}
    if all(pin is not None for pin in servo.values()):
        channels = {}
        for bar, pin in servo.items():
            if pin not in HW_PWM_CHANNEL:
                errors.append(f"led_tilt.servo.gpio.{bar} = GPIO{pin} is not a hardware PWM pin "
                              "(PWM0: GPIO12/18, PWM1: GPIO13/19)")
                continue
            channels[bar] = HW_PWM_CHANNEL[pin]
            configured = _get(config, f"led_tilt.servo.pwm_channel.{bar}")
            if configured is not None and configured != channels[bar]:
                errors.append(f"led_tilt.servo.pwm_channel.{bar} = {configured} but GPIO{pin} "
                              f"is PWM{channels[bar]}")
        if len(channels) == 2 and len(set(channels.values())) == 1:
            errors.append("led_tilt.servo.gpio.led1 and led_tilt.servo.gpio.led3 are both on "
                          f"PWM{channels['led1']}; they need different hardware PWM channels")
    return errors
