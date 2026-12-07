function [x_ref, v_ref, x_tgt, capturing, cam_id, shot_idx, phase, done, stop_sim] = ...
    hfb_sequencer(t, x, v, tilt_busy, plan_x, plan_n, x_home, M, plan_err, home_ok) %#codegen
%HFB_SEQUENCER Capture sequencer state machine (MATLAB Function fallback; no Stateflow).
%   Beta plan: for each shot: move -> settle -> wait for LED tilt idle -> capture cam01 -> gap ->
%   capture cam02 -> next shot. Optional return to home, then done. Units: cm, s.
%   M.mode 1 (trapezoid, old): trapezoidal velocity to the target; settled = |x - target| <=
%     settle_tol and |v| <= settle_vel for settle_hold seconds (needs a position sensor).
%   M.mode 2 (timed DC, owner 2026-11-21): constant speed M.v_dc_cm_s for the time the timed
%     estimate needs; the carriage really stops at target + plan_err(k) (cm, per-stop position
%     error, no encoder); settle = a fixed wait M.settle_fixed_s (no position sensor is read).
%     x_tgt stays the timed target (what the Pi believes); x_ref holds the actual stop.
%     Homing at the end runs into the rail end, so the home stop has no error.
%   Interlock (homefarm.A pi/hw/interlock.py, owner 2026-11-22): a bridge move starts only while
%   every LED bar is at home / at the safe angle (home_ok, from hfb_led_monitor): phase 0 waits.
%   phase: 0 wait bars home, 1 move, 2 settle, 3 wait tilt, 4 cam01, 5 gap, 6 cam02, 7 return, 8 done
%   stop_sim = 1 once the session has been done for M.post_done_s (0: stop at once; a test
%   sets it to watch the LED bars tilt at park after the session).
persistent ph nxt k t0 x0 x1 e1 t_ok t_done
if isempty(ph)
    ph = 0; nxt = 1; k = 1; t0 = 0; x0 = x_home; x1 = plan_x(1); e1 = 0; t_ok = -1; t_done = -1;
    if M.mode >= 1.5, e1 = plan_err(1); end
end
timed = M.mode >= 1.5;
tol = M.settle_tol_mm / 10; vtol = M.settle_vel_mm_s / 10;
ph_in = ph;                                        % phase at the start of this step
x_stop = x1 + e1;                                  % where the carriage really stops
if timed
    [s, sd, T] = const_speed(t - t0, x_stop - x0, M.v_dc_cm_s);
else
    [s, sd, T] = trap(t - t0, x1 - x0, M.v_max_cm_s, M.a_max_cm_s2);
end
x_ref = x0 + s; v_ref = sd;
capturing = 0; cam_id = 0; done = 0; stop_sim = 0;
x_tgt = x1;                                        % target of this step (before any transition)

switch ph
    case 0                                         % wait until the bars are at rest
        if home_ok >= 0.5
            ph = nxt; t0 = t;
        end
    case {1, 7}                                    % moving (to a shot or home)
        if t - t0 >= T
            if ph == 7
                ph = 8;
            else
                ph = 2; t_ok = -1;
            end
        end
    case 2                                         % settling
        if timed
            if t_ok < 0, t_ok = t; end             % fixed wait from the end of the move
            if t - t_ok >= M.settle_fixed_s
                ph = 3;
            end
        elseif abs(x - x1) <= tol && abs(v) <= vtol
            if t_ok < 0, t_ok = t; end
            if t - t_ok >= M.settle_hold_s
                ph = 3;
            end
        else
            t_ok = -1;
        end
    case 3                                         % wait until LED tilt is idle
        if tilt_busy < 0.5
            ph = 4; t0 = t;                        % t0 reused as phase start
        end
    case 4
        capturing = 1; cam_id = 1;
        if t - t0 >= M.capture_s, ph = 5; t0 = t; end
    case 5
        capturing = 1;
        if t - t0 >= M.cam_gap_s, ph = 6; t0 = t; end
    case 6
        capturing = 1; cam_id = 2;
        if t - t0 >= M.capture_s
            if k < plan_n
                k = k + 1; ph = 0; nxt = 1; x0 = x_stop; x1 = plan_x(k); t0 = t;
                e1 = 0; if timed, e1 = plan_err(k); end
            elseif M.return_home >= 0.5
                ph = 0; nxt = 7; x0 = x_stop; x1 = x_home; e1 = 0; t0 = t;
            else
                ph = 8;
            end
        end
    otherwise
        done = 1;
        if t_done < 0, t_done = t; end
        stop_sim = double(t - t_done >= M.post_done_s);
end
% Hold the reference during settle and capture, also on the step that leaves capture (6 -> 1/7):
% before 2026-11-21 that step emitted the stale profile (about the previous start) for one step.
if ph_in == 0                                      % waiting for the bars: stand where it is
    x_ref = x0; v_ref = 0;
elseif (ph_in >= 2 && ph_in <= 6) || (ph >= 2 && ph <= 6)
    x_ref = x_stop; v_ref = 0;
end
shot_idx = k; phase = ph;
end

function [s, sd, T] = const_speed(tau, D, v)
% Timed DC drive: constant speed v from the start (no ramp), for |D| / v seconds.
L = abs(D); sg = sign(D);
if L <= 0
    s = 0; sd = 0; T = 0; return
end
T = L / v;
tau = min(max(tau, 0), T);
s = sg * v * tau;
sd = sg * v;
if tau >= T, sd = 0; end
end

function [s, sd, T] = trap(tau, D, vmax, amax)
% Trapezoidal (or triangular) velocity profile for a move of signed length D.
L = abs(D); sg = sign(D);
if L <= 0
    s = 0; sd = 0; T = 0; return
end
ta = vmax / amax;
if amax * ta^2 >= L                                % triangular
    ta = sqrt(L / amax); vp = amax * ta; tc = 0;
else
    vp = vmax; tc = (L - amax * ta^2) / vmax;
end
T = 2 * ta + tc;
tau = min(max(tau, 0), T);
if tau < ta
    s = 0.5 * amax * tau^2; sd = amax * tau;
elseif tau < ta + tc
    s = 0.5 * amax * ta^2 + vp * (tau - ta); sd = vp;
else
    r = T - tau;
    s = L - 0.5 * amax * r^2; sd = amax * r;
end
s = sg * s; sd = sg * sd;
end
