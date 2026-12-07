function R = hfb_run_struct(P, s_y, dx, H, n_shots)
%HFB_RUN_STRUCT Run variables of homefarm_b_mockup (defaults = P.search values).
%   R.s_y, R.dx, R.H (cm), R.n_shots, R.plan_x (1x8), R.plan_n, R.x_home (cm), R.fits (0/1),
%   R.plan_err (1x8, cm): per-stop position error of the timed DC rail (P.motion.mode 2),
%   gaussian with sd P.geo.pos_err_sd_mm, fixed seed P.motion.pos_err_seed; zeros in mode 1.
if nargin < 2, s_y = P.search.s_y_cm; end
if nargin < 3, dx = P.search.dx_cm; end
if nargin < 4, H = P.search.H_cm; end
if nargin < 5, n_shots = P.search.shots; end
[plan_x, plan_n, x_home, fits] = hfb_plan(dx, n_shots, P);
plan_err = zeros(1, numel(plan_x));
if P.motion.mode >= 1.5 && P.geo.pos_err_sd_mm > 0
    s = RandStream('twister', 'Seed', P.motion.pos_err_seed);
    plan_err = randn(s, 1, numel(plan_x)) * P.geo.pos_err_sd_mm / 10;
end
R = struct('s_y', s_y, 'dx', dx, 'H', H, 'n_shots', n_shots, 'plan_x', plan_x, ...
    'plan_n', plan_n, 'x_home', x_home, 'fits', double(fits), 'plan_err', plan_err);
end
