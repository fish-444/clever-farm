function r = test_S6_water()
%TEST_S6 Water level: constant level + noise (ripple off) gives the set value within noise:
%   |mean - level| <= 3 sigma / sqrt(n), sample std within 25 % of sigma, every sample within
%   level +- 4 sigma, and no alert at the default level.
P = hfb_params();
P.water.ripple_amp_cm = 0;
R = hfb_run_struct(P);
[~, out] = hfb_run_once(P, R);
ts = out.logsout.get('level_cm').Values;
lo = squeeze(out.logsout.get('alert_low').Values.Data);
hi = squeeze(out.logsout.get('alert_high').Values.Data);
% keep one value per sensor sample (in case the log holds repeated steps)
[~, iu] = unique(round(ts.Time / P.water.sample_s));
lv = squeeze(ts.Data); lv = lv(iu);
n = numel(lv); s = P.water.noise_sd_cm; L = P.water.level_below_rail_cm;
pass = abs(mean(lv) - L) <= 3 * s / sqrt(n) && abs(std(lv) - s) <= 0.25 * s && ...
    all(abs(lv - L) <= 4 * s) && ~any(lo) && ~any(hi);
r = struct('id', 'S6', 'pass', pass, 'detail', sprintf( ...
    'n %d, mean %.4f (set %.2f, 3s/sqrt(n) %.4f), std %.4f (sigma %.2f), alerts %d/%d', ...
    n, mean(lv), L, 3 * s / sqrt(n), std(lv), s, any(lo), any(hi)));
end
