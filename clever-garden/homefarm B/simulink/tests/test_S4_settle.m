function r = test_S4_settle()
%TEST_S4 Rail motion: every capture starts after settling and the residual vibration
%   |x - actual stop| during every capture window stays within P.motion.settle_tol_mm.
%   mode 1 (trapezoid + settle check, old): default and a harsh case (3 Hz, zeta 0.02, 20 cm/s2).
%   mode 2 (timed DC, owner 2026-11-21; default): fixed settle wait, no position sensor; also the
%   stop error at the captures must equal the injected R.plan_err (carried, not hidden).
%   Pass: mode 1 default + harsh and mode 2 default. Mode 2 harsh is reported only: a fixed
%   wait does not adapt to the dynamics (finding, not a requirement).
P = hfb_params();
P1 = P; P1.motion.mode = 1;
H1 = P1; H1.motion.f_n_hz = 3; H1.motion.zeta = 0.02; H1.motion.a_max_cm_s2 = 20;
H2 = P; H2.motion.f_n_hz = 3; H2.motion.zeta = 0.02;
cases = {'mode1 default', P1, true; 'mode1 harsh', H1, true; 'mode2 default', P, true; ...
         'mode2 harsh (info)', H2, false};
ok = true; txt = '';
for i = 1:size(cases, 1)
    Q = cases{i, 2};
    R = hfb_run_struct(Q);
    res = hfb_run_once(Q, R);
    want_err = max(abs(R.plan_err(1:R.plan_n))) * 10;
    % A interlock (2026-11-22): every move with the bars at home, no bar change off park
    a_ok = res.move_tilted == 0 && res.tilt_unparked == 0 && res.violations == 0;
    pass_i = res.n_captures == R.plan_n && res.resid_max_mm <= Q.motion.settle_tol_mm && ...
        abs(res.pos_err_max_mm - want_err) <= 1e-6;
    if cases{i, 3}, ok = ok && pass_i; end
    ok = ok && a_ok;                               % required in every case, also the info case
    txt = [txt, sprintf('%s: captures %d/%d, resid max %.4f mm (bound %.2f), stop error max %.3f mm (injected %.3f), settle %s s, session %.2f s, move_tilted %d, tilt_unparked %d%s; ', ...
        cases{i, 1}, res.n_captures, R.plan_n, res.resid_max_mm, Q.motion.settle_tol_mm, ...
        res.pos_err_max_mm, want_err, mat2str(round(res.settle_s, 2)), res.session_s, ...
        res.move_tilted, res.tilt_unparked, ternary(pass_i, '', ' [over bound]'))]; %#ok<AGROW>
end
r = struct('id', 'S4', 'pass', ok, 'detail', strtrim(txt));
end

function s = ternary(c, a, b)
if c, s = a; else, s = b; end
end
