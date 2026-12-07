function r = test_S5_interlock()
%TEST_S5 Interlock = homefarm.A pi/hw/interlock.py rules (owner 2026-11-22: B follows A).
%   (a) normal session: every capture with the bars at home, no move with a bar off home,
%       no bar change while not parked, no change during a capture (violations 0).
%   (b) a 30 deg request in the middle of capture 2 (bridge not parked): refused, nothing moves
%       during the session (at the very end, back at park, the grade tilt may start: allowed).
%   (c) a 30 deg request at park after the session: applied (bars reach 30 deg).
%   (d) a 50 deg request at park (above tilt_max_deg 35): refused; the bars take the grade
%       tilt instead (also allowed only at park, after the session).
%   (e) bars start at 20 deg: the first bridge move waits until they are home (phase 0).
%   Pass: all five.
P = hfb_params();
R = hfb_run_struct(P);
home = P.led.tilt_home_deg;
tilt_of = @(out) fix_shape(squeeze(out.logsout.get('tilt').Values.Data));
clean = @(res) res.violations == 0 && res.move_tilted == 0 && res.tilt_unparked == 0;

[a, oa] = hfb_run_once(P, R);
ok_a = clean(a) && all(abs(a.geo_at_capture.tilt13_deg - home) <= P.led.home_tol_deg) && ...
    a.n_captures == R.plan_n;
txt = sprintf('(a) captures %d, tilt at captures %s, violations %d, move_tilted %d, tilt_unparked %d, session %.2f s', ...
    a.n_captures, mat2str(unique(a.geo_at_capture.tilt13_deg)'), a.violations, a.move_tilted, a.tilt_unparked, a.session_s);
tilt_a = tilt_of(oa); %#ok<NASGU>

G = a.geo_at_capture;
Q = P; Q.led.inject_cmd_t_s = (G.t_start(2) + G.t_end(2)) / 2; Q.led.inject_cmd_deg = 30;
[b, ob] = hfb_run_once(Q, R);
tb = tilt_of(ob);
tbt = ob.logsout.get('tilt').Values.Time;
phl = ob.logsout.get('phase').Values;
ph_at = interp1(phl.Time, squeeze(phl.Data), tbt, 'previous', 'extrap');
in_session = ph_at < 7.5;                          % phase 8 = done at park: the grade tilt may start
tb_s = tb(in_session, :);
ok_b = clean(b) && b.refused >= 1 && max(abs(tb_s(:) - home)) <= P.led.home_tol_deg;
txt = [txt, sprintf('; (b) inject 30 deg at %.2f s (capture 2): refused %d, max tilt in the session %.3g deg', ...
    Q.led.inject_cmd_t_s, b.refused, max(tb_s(:)))];

Q = P; Q.motion.post_done_s = 6; Q.led.inject_cmd_t_s = a.session_s + 1; Q.led.inject_cmd_deg = 30;
[c, oc] = hfb_run_once(Q, R);
tc = tilt_of(oc);
ok_c = clean(c) && abs(tc(end, 1) - 30) <= 1e-6;
txt = [txt, sprintf('; (c) inject 30 deg at park after the session (%.2f s): final %.1f deg, tilt_unparked %d', ...
    Q.led.inject_cmd_t_s, tc(end, 1), c.tilt_unparked)];

Q.led.inject_cmd_deg = 50;
[d, od] = hfb_run_once(Q, R);
td = tilt_of(od);
grade = hfb_grade_tilt(R.H - P.geo.h_bar_cm, P.led);
ok_d = clean(d) && d.refused >= 1 && abs(td(end, 1) - grade) <= 1e-6 && max(td(:)) <= P.led.tilt_max_deg;
txt = [txt, sprintf('; (d) inject 50 deg at park: refused %d, final %.1f deg (grade tilt %.1f)', ...
    d.refused, td(end, 1), grade)];

Q = P; Q.led.tilt_init_deg = 20;
e = hfb_run_once(Q, R);
want_wait = 20 / P.led.tilt_rate_deg_s;
ok_e = clean(e) && e.wait_home_s >= want_wait - 0.01 && e.n_captures == R.plan_n;
txt = [txt, sprintf('; (e) bars start at 20 deg: waited %.2f s for home before moving (>= %.2f), move_tilted %d', ...
    e.wait_home_s, want_wait, e.move_tilted)];

cnt = @(z) sprintf('v%d/mt%d/tu%d', z.violations, z.move_tilted, z.tilt_unparked);
txt = [txt, sprintf('; ok a-e %d%d%d%d%d; counters a %s b %s c %s d %s e %s', ok_a, ok_b, ok_c, ok_d, ok_e, ...
    cnt(a), cnt(b), cnt(c), cnt(d), cnt(e))];
r = struct('id', 'S5', 'pass', ok_a && ok_b && ok_c && ok_d && ok_e, 'detail', txt);
end

function t = fix_shape(t)
if size(t, 2) ~= 2, t = t'; end
end
