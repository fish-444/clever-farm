function [cmd, refused] = hfb_led_interlock(t, H, x, phase, x_park, P) %#codegen
%HFB_LED_INTERLOCK Tilt command for LED bars 1 and 3, following homefarm.A pi/hw/interlock.py.
%   A's rules (reference, D25; owner 2026-11-22: B follows A):
%   1. A tilt command outside [tilt_min_deg, tilt_max_deg] is refused (not clamped).
%   2. A bar may tilt only while the bridge is parked: |x - x_park| <= P.led.park_tol_mm.
%   3. The bridge may move only while every bar is at home (or at safe_while_moving_deg); the
%      sequencer waits for that (phase 0). So during a capture session (phase 0..7) the
%      command is home; the grade tilt is applied only when parked and the session is done.
%   An injected test command (P.led.inject_cmd_t_s >= 0) is a one-shot request at that time,
%   like a call to Interlock.tilt(): refused (and dropped) when a rule forbids it, else it is
%   applied and kept (manual command) until the end of the run.
%   cmd = [bar1 bar3] (deg); refused = number of refused requests (grade-rule requests are
%   re-made every step, so they count once per step they are refused).
persistent last nref manual inject_done
if isempty(last)
    last = P.led.tilt_init_deg; nref = 0; manual = -1; inject_done = 0;
end
home = P.led.tilt_home_deg;
parked = abs(x - x_park) * 10 <= P.led.park_tol_mm;
session = phase < 7.5;                              % 0..7 = session running, 8 = done

% one-shot injected request
if P.led.inject_cmd_t_s >= 0 && t >= P.led.inject_cmd_t_s && inject_done < 0.5
    inject_done = 1;
    d = P.led.inject_cmd_deg;
    if in_range(d, P.led) && parked && ~session
        manual = d;
    else
        nref = nref + 1;
    end
end

if session
    want = home;                                    % bridge moves in a session: bars at home
elseif manual >= 0
    want = manual;
else
    want = hfb_grade_tilt(H - P.geo.h_bar_cm, P.led);
    if want < 0, want = last; end                   % grade gives no tilt: keep the last command
end

if want == last
    % nothing to do
elseif want == home
    last = want;                                    % going home is always allowed (A: home_tilt)
elseif in_range(want, P.led) && parked
    last = want;
else
    nref = nref + 1;                                % refused: nothing moves
end
cmd = [last, last];
refused = nref;
end

function ok = in_range(d, L)
ok = d >= L.tilt_min_deg && d <= L.tilt_max_deg;
end
