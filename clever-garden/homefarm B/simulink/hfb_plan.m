function [plan_x, plan_n, x_home, fits, reason] = hfb_plan(dx, n_shots, P)
%HFB_PLAN Beta (fixed) shot plan: n_shots positions spaced by dx, centred on the bed.
%   plan_x  1x8 carriage centre positions (cm, bed frame), padded with the last position
%   x_home  home position = low end of the usable rail range
%   fits    true if every position is inside the usable rail range
%   Usable range = [rail_x_min + carriage_w/2, rail_x_max - carriage_w/2].
nmax = 8;
plan_n = min(max(round(n_shots), 1), nmax);
xs = P.geo.bed_x_cm / 2 + ((1:plan_n) - (plan_n + 1) / 2) * dx;
lo = P.motion.rail_x_min_cm + P.motion.carriage_w_x_cm / 2;
hi = P.motion.rail_x_max_cm - P.motion.carriage_w_x_cm / 2;
x_home = lo;
fits = all(xs >= lo - 1e-9 & xs <= hi + 1e-9);
reason = '';
if ~fits
    reason = sprintf('plan %.1f..%.1f cm outside usable rail %.1f..%.1f cm', xs(1), xs(end), lo, hi);
end
plan_x = [xs, repmat(xs(end), 1, nmax - plan_n)];
end
