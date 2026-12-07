function [busy, violations, at_home] = hfb_led_monitor(angle, cmd, capturing, L) %#codegen
%HFB_LED_MONITOR Tilt busy flag, interlock violation counter and the "bars at rest" flag.
%   busy = 1 while any bar angle has not reached its command.
%   violations = cumulative number of steps in which a bar angle changed during a capture
%   (must stay 0).
%   at_home = 1 when every bar is at L.tilt_home_deg, or at L.safe_while_moving_deg when that is
%   set (>= -360), within L.home_tol_deg: homefarm.A Interlock.bars_at_rest(). The sequencer
%   starts a bridge move only while at_home = 1 (owner 2026-11-22: B follows A).
persistent prev nviol
if isempty(prev)
    prev = angle; nviol = 0;
end
moving = any(abs(angle - prev) > 1e-9);
if moving && capturing >= 0.5
    nviol = nviol + 1;
end
prev = angle;
busy = double(any(abs(angle - cmd) > 1e-6) || moving);
violations = nviol;
rest = abs(angle - L.tilt_home_deg) <= L.home_tol_deg;
if L.safe_while_moving_deg >= -360
    rest = rest | (abs(angle - L.safe_while_moving_deg) <= L.home_tol_deg);
end
at_home = double(all(rest) && ~moving);
end
