function [res, out] = hfb_run_once(P, R)
%HFB_RUN_ONCE Simulate homefarm_b_mockup once and summarise the session.
%   res.session_s        time until the sequencer reports done (s)
%   res.n_captures       capture windows seen (should equal R.plan_n)
%   res.resid_max_mm     max |x - actual stop| during any capture window (mm): vibration only
%   res.pos_err_max_mm   max |actual stop - timed target| at captures (mm; 0 in mode 1)
%   res.settle_s         per shot: end of move to settled (s), 1 x plan_n
%   res.violations       interlock violations (must be 0)
%   res.refused          tilt requests refused by the interlock (homefarm.A rules)
%   res.move_tilted      steps the carriage moved (phase 1 or 7) with a bar off home: must be 0
%   res.tilt_unparked    steps a bar angle changed while the carriage was not parked: must be 0
%   res.wait_home_s      total time spent in phase 0 (waiting for the bars before a move)
%   res.geo_at_capture   table of geometry outputs at each capture start
%   out = Simulink.SimulationOutput (logsout inside).
mdl = 'homefarm_b_mockup';
here = fileparts(mfilename('fullpath'));
if ~bdIsLoaded(mdl), load_system(fullfile(here, [mdl '.slx'])); end
in = Simulink.SimulationInput(mdl);
in = in.setVariable('P', P);
in = in.setVariable('R', R);
out = sim(in);
L = out.logsout;
sig = @(n) L.get(n).Values;
cap = sig('capturing'); t = cap.Time; c = squeeze(cap.Data) > 0.5;
done = squeeze(sig('done').Data) > 0.5;
x = interp1(sig('x').Time, squeeze(sig('x').Data), t);
xt = squeeze(sig('x_tgt').Data);
ph = squeeze(sig('phase').Data);
res = struct();
k = find(done, 1);
if isempty(k), res.session_s = NaN; else, res.session_s = t(k); end
starts = find(diff([false; c]) == 1);
ends = find(diff([c; false]) == -1);
res.n_captures = numel(starts);
xr = squeeze(sig('x_ref').Data);                  % held at the actual stop during capture
r = abs(x - xr) * 10;
res.resid_max_mm = max([0; r(c)]);
res.pos_err_max_mm = max([0; abs(xr(c) - xt(c)) * 10]);
% settle time per shot: first step in phase 2 to first step in phase 3
p2 = find(diff([0; ph == 2]) == 1); p3 = find(diff([0; ph == 3]) == 1);
n = min(numel(p2), numel(p3));
res.settle_s = (t(p3(1:n)) - t(p2(1:n)))';
v = squeeze(sig('violations').Data); res.violations = v(end);
h = squeeze(sig('refused').Data); res.refused = h(end);
gnames = {'overlap_top', 'disp_top_px', 'scale', 'sigma_z_top', 'sigma_z_rail', 'uncovered_top_cm', ...
    'bar_frac_cam01', 'bar_frac_cam02', 'x_stereo_cov', 'cross_disp_px', 'overlap_top_min', ...
    'disp_pos_sd_px', 'sigma_z_top_timed'};
G = table();
G.t_start = t(starts); G.t_end = t(ends); G.x_cm = x(starts);
for i = 1:numel(gnames)
    d = squeeze(sig(gnames{i}).Data);
    G.(gnames{i}) = d(starts);
end
tl = sig('tilt'); tilt = squeeze(tl.Data); if size(tilt, 1) == 2 && size(tilt, 2) ~= 2, tilt = tilt'; end
G.tilt13_deg = tilt(starts, 1);
% interlock checks against homefarm.A rules, on the sequencer time base
tt = tl.Time; ti = interp1(tt, tilt, t, 'previous', 'extrap');
off_home = any(abs(ti - P.led.tilt_home_deg) > P.led.home_tol_deg, 2);
if P.led.safe_while_moving_deg >= -360
    off_home = off_home & any(abs(ti - P.led.safe_while_moving_deg) > P.led.home_tol_deg, 2);
end
res.move_tilted = sum((ph == 1 | ph == 7) & off_home);
changed = [false; any(abs(diff(ti)) > 1e-9, 2)];
parked = abs(x - R.x_home) * 10 <= P.led.park_tol_mm;
res.tilt_unparked = sum(changed & ~parked);
dts = [diff(t); 0];
res.wait_home_s = sum(dts(ph == 0));
res.geo_at_capture = G;
end
