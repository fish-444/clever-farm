function g = hfb_geometry(s_y, dx, H, h_plant, tilt13, n_shots, G) %#codegen
%HFB_GEOMETRY Closed-form camera geometry of the homefarm B rig (prompt 2026-11-19 sec 3).
%   g = hfb_geometry(s_y, dx, H, h_plant, tilt13, n_shots, G)
%   s_y      lane spacing between cam01 and cam02 across the bed (cm)
%   dx       shot spacing of the same camera along the rail (cm) = along-rail baseline
%   H        lens height above the plant top (cm)
%   h_plant  plant top above the pot rail (cm); lens above rail = H + h_plant
%   tilt13   tilt of LED bars 1 and 3 (deg, toward the bed centre); bar 2 is fixed at 0
%   n_shots  shots per session (beta plan, centred on the bed, spaced by dx)
%   G        P.geo from hfb_params (numeric struct)
%
%   Pinhole, parallel straight-down cameras, cameras at y = bar2 -+ s_y/2.
%   Rail sag (G.sag_mm) is applied as the worst case (mid span): it lowers the lens.
%   Timed DC rail (owner 2026-11-21): each stop is off by sd G.pos_err_sd_mm, so the along-rail
%   baseline dx has sd sigma_dx = sqrt(2) * pos_err_sd. Carried into overlap_top_min (at dx +
%   2 sigma_dx), disp_pos_sd_px (spread of the expected disparity) and sigma_z_top_timed (depth
%   sd if the baseline came from the timed estimate; marker poses shrink this).
%   G.long_side_along_x = 0 (confirmed 2026-11-21): the image long side runs along y.
%   Capture modes (2026-11-27): G.long_side_along_x = 1 gives mode M1 (fixed cameras, cross-lane pair at
%   x = G.fixed_x_cm, outputs cross_*, y_both_*, x_fixed_cov_*); the along-rail plan outputs (x_stereo_cov*,
%   x_mono_cov*) serve M2/M3. Mode differences are parameters, not a second implementation.
%   Python tier1.py is the reference owner of these formulas; this file mirrors them.
%   Lengths cm, angles deg, disparity px. Output fields are all scalars except bar_frac (1x2).

% ---- field of view and focal length --------------------------------------------------------
W = G.res_px(1); Hp = G.res_px(2);                % long, short image side (px)
if G.fov_preset == 2
    hf = G.fov_manual_hv_deg(1); vf = G.fov_manual_hv_deg(2);
else
    fd = hypot(W, Hp) / 2 / tand(G.fov_diag_deg / 2);
    hf = 2 * atand(W / 2 / fd); vf = 2 * atand(Hp / 2 / fd);
end
hf = hf * G.fov_scale; vf = vf * G.fov_scale;
if G.long_side_along_x >= 0.5
    nx = W; ny = Hp; fovx = hf; fovy = vf;
else
    nx = Hp; ny = W; fovx = vf; fovy = hf;
end
fx = (nx / 2) / tand(fovx / 2);                   % px, used for the along-rail pair
fy = (ny / 2) / tand(fovy / 2);                   % px, used for the cross-lane pair
Tx = tand(fovx / 2); Ty = tand(fovy / 2);

% ---- depths --------------------------------------------------------------------------------
Z_top = H - G.sag_mm / 10;                        % lens to plant top (= Z_min)
Z_rail = Z_top + h_plant;                         % lens to pot rail

% ---- along-rail pair -----------------------------------------------------------------------
wx_top = 2 * Z_top * Tx;  wy_top = 2 * Z_top * Ty;
wx_rail = 2 * Z_rail * Tx; wy_rail = 2 * Z_rail * Ty;
overlap_top = 1 - dx / wx_top;
overlap_rail = 1 - dx / wx_rail;
disp_top_px = fx * dx / Z_top;                    % full resolution
scale = 0;
for i = 1:numel(G.downscales)
    if scale == 0 && disp_top_px * G.downscales(i) <= G.num_disparities
        scale = G.downscales(i);
    end
end
if scale > 0
    sigma_z_top = Z_top^2 * G.sigma_d_px / (fx * scale * dx);
    sigma_z_rail = Z_rail^2 * G.sigma_d_px / (fx * scale * dx);
else
    sigma_z_top = NaN; sigma_z_rail = NaN;
end

% ---- cross-lane pair (check only) ----------------------------------------------------------
cross_disp_px = fy * s_y / Z_top;
cross_overlap = 1 - s_y / wy_top;
cross_sigma_z = Z_top^2 * G.sigma_d_px / (fy * s_y);  % full resolution

% ---- LED bars in view and lane coverage across y -------------------------------------------
yc = G.bar_y_cm(2) + [-s_y / 2, s_y / 2];        % cam01, cam02
tilts = [tilt13, 0, -tilt13];                     % bars 1, 2, 3; positive = face toward +y
b = G.bar_width_cm / 2; th = G.bar_thickness_cm / 2;
blk = zeros(2, 3, 2);                             % blocked v-interval [lo hi] per cam, bar
bar_frac = zeros(1, 2);
for c = 1:2
    iv = zeros(3, 2);
    for k = 1:3
        iv(k, :) = bar_interval(G.bar_y_cm(k) - yc(c), G.h_bar_cm, b, th, tilts(k));
        blk(c, k, :) = iv(k, :);
    end
    bar_frac(c) = union_len(max(iv, -Ty), Ty, -Ty) / (2 * Ty);
    bar_frac(c) = min(1, bar_frac(c));
end
[unc_top, margin_top] = lane_cover(yc, Z_top, Ty, blk, G.bed_y_cm);
[unc_rail, ~] = lane_cover(yc, Z_rail, Ty, blk, G.bed_y_cm);

% ---- beta plan along x (centred on the bed) ------------------------------------------------
nmax = 8;
n = min(max(round(n_shots), 1), nmax);
xs = zeros(1, nmax);
for i = 1:n
    xs(i) = G.bed_x_cm / 2 + (i - (n + 1) / 2) * dx;
end
pairs = zeros(nmax, 2);
mono = zeros(nmax, 2);
pairs_r = zeros(nmax, 2);
mono_r = zeros(nmax, 2);
for i = 1:nmax
    if i <= n
        mono(i, :) = clip([xs(i) - wx_top / 2, xs(i) + wx_top / 2], G.bed_x_cm);
        mono_r(i, :) = clip([xs(i) - wx_rail / 2, xs(i) + wx_rail / 2], G.bed_x_cm);
    end
    if i < n
        pairs(i, :) = clip([xs(i + 1) - wx_top / 2, xs(i) + wx_top / 2], G.bed_x_cm);
        pairs_r(i, :) = clip([xs(i + 1) - wx_rail / 2, xs(i) + wx_rail / 2], G.bed_x_cm);
    end
end
x_stereo_cov = union_len(pairs, G.bed_x_cm, 0) / G.bed_x_cm;
x_stereo_cov_rail = union_len(pairs_r, G.bed_x_cm, 0) / G.bed_x_cm;   % same plan on the plane z = 0
x_mono_cov_rail = union_len(mono_r, G.bed_x_cm, 0) / G.bed_x_cm;

% ---- timed-rail position error ------------------------------------------------------------
sigma_dx = sqrt(2) * G.pos_err_sd_mm / 10;      % cm
overlap_top_min = 1 - (dx + 2 * sigma_dx) / wx_top;
disp_pos_sd_px = fx * sigma_dx / Z_top;
sigma_z_top_timed = sqrt(sigma_z_top^2 + (Z_top * sigma_dx / dx)^2);
x_mono_cov = union_len(mono, G.bed_x_cm, 0) / G.bed_x_cm;

% ---- capture-mode additions (2026-11-27): cross-lane pair at one fixed x, y seen by both ----------
% Cross-lane pair as the stereo pair (mode M1, or a check in M2): the matcher range applies to the
% cross-lane disparity with the same downscale list; the x width comes from one position G.fixed_x_cm.
cross_scale = 0;
for i = 1:numel(G.downscales)
    if cross_scale == 0 && cross_disp_px * G.downscales(i) <= G.num_disparities
        cross_scale = G.downscales(i);
    end
end
if cross_scale > 0
    cross_sigma_z_scaled = Z_top^2 * G.sigma_d_px / (fy * cross_scale * s_y);
else
    cross_sigma_z_scaled = NaN;
end
cross_overlap_rail = 1 - s_y / wy_rail;
yg = (G.cover_grid_cm / 2):G.cover_grid_cm:(G.bed_y_cm - G.cover_grid_cm / 2);   % cell centres across y
seen_top = false(2, numel(yg)); seen_rail = false(2, numel(yg));
for c = 1:2
    bc = reshape(blk(c, :, :), 3, 2);
    seen_top(c, :) = hfb_y_seen(yg, yc(c), Z_top, Ty, bc);
    seen_rail(c, :) = hfb_y_seen(yg, yc(c), Z_rail, Ty, bc);
end
y_both_top_cm = sum(seen_top(1, :) & seen_top(2, :)) * G.cover_grid_cm;
y_both_rail_cm = sum(seen_rail(1, :) & seen_rail(2, :)) * G.cover_grid_cm;
y_any_top_cm = sum(seen_top(1, :) | seen_top(2, :)) * G.cover_grid_cm;
xf = G.fixed_x_cm;
x_fixed_cov_top = union_len(clip([xf - wx_top / 2, xf + wx_top / 2], G.bed_x_cm), G.bed_x_cm, 0) / G.bed_x_cm;
x_fixed_cov_rail = union_len(clip([xf - wx_rail / 2, xf + wx_rail / 2], G.bed_x_cm), G.bed_x_cm, 0) / G.bed_x_cm;

g = struct('fx', fx, 'fy', fy, 'fovx', fovx, 'fovy', fovy, 'Z_top', Z_top, 'Z_rail', Z_rail, ...
    'wx_top', wx_top, 'wy_top', wy_top, 'wx_rail', wx_rail, 'wy_rail', wy_rail, ...
    'overlap_top', overlap_top, 'overlap_rail', overlap_rail, 'disp_top_px', disp_top_px, ...
    'sigma_dx_cm', sigma_dx, 'overlap_top_min', overlap_top_min, 'disp_pos_sd_px', disp_pos_sd_px, ...
    'sigma_z_top_timed', sigma_z_top_timed, ...
    'scale', scale, 'disp_top_scaled_px', disp_top_px * scale, ...
    'sigma_z_top', sigma_z_top, 'sigma_z_rail', sigma_z_rail, ...
    'cross_disp_px', cross_disp_px, 'cross_overlap', cross_overlap, 'cross_sigma_z', cross_sigma_z, ...
    'bar_frac', bar_frac, 'bar_frac_max', max(bar_frac), ...
    'uncovered_top_cm', unc_top, 'uncovered_rail_cm', unc_rail, 'y_margin_top_cm', margin_top, ...
    'x_first', xs(1), 'x_last', xs(n), 'x_stereo_cov', x_stereo_cov, 'x_mono_cov', x_mono_cov, ...
    'Tx', Tx, 'Ty', Ty, 'yc', yc, 'blk', blk, 'cross_scale', cross_scale, ...
    'cross_disp_scaled_px', cross_disp_px * cross_scale, 'cross_sigma_z_scaled', cross_sigma_z_scaled, ...
    'cross_overlap_rail', cross_overlap_rail, 'y_both_top_cm', y_both_top_cm, ...
    'y_both_rail_cm', y_both_rail_cm, 'y_any_top_cm', y_any_top_cm, ...
    'x_fixed_cov_top', x_fixed_cov_top, 'x_fixed_cov_rail', x_fixed_cov_rail, ...
    'x_stereo_cov_rail', x_stereo_cov_rail, 'x_mono_cov_rail', x_mono_cov_rail);
end

% ============================================================================================
function iv = bar_interval(e, h, b, th, tilt)
% Image v-interval (v = y/z, z down from the lens) covered by a bar whose centre is e cm off the
% camera axis in y and h cm below the lens. Cross-section: width 2b, thickness 2th, rotated by tilt.
% Untilted, zero thickness: visible iff |e| - b < h*tan(vfov/2) (prompt sec 3).
u = [cosd(tilt), sind(tilt)];
w = [-sind(tilt), cosd(tilt)];
lo = inf; hi = -inf; behind = false;
for su = [-1, 1]
    for sw = [-1, 1]
        y = e + su * b * u(1) + sw * th * w(1);
        z = h + su * b * u(2) + sw * th * w(2);
        if z > 1e-6
            v = y / z;
            lo = min(lo, v); hi = max(hi, v);
        else
            behind = true;
        end
    end
end
if behind                                          % part of the bar at or above the lens plane
    if e >= 0, hi = inf; else, lo = -inf; end
    if ~isfinite(lo) && ~isfinite(hi), lo = -inf; hi = inf; end
    if lo == inf, lo = hi; end                     % all corners behind: degenerate
    if hi == -inf, hi = lo; end
end
if lo > hi, lo = 0; hi = 0; end
iv = [lo, hi];
end

function L = union_len(iv, top, bottom)
% Length of the union of intervals (rows [lo hi]) clipped to [bottom top].
lo = min(max(iv(:, 1), bottom), top);
hi = min(max(iv(:, 2), bottom), top);
[lo, idx] = sort(lo);
hi = hi(idx);
L = 0; cur_lo = -inf; cur_hi = -inf;
for i = 1:numel(lo)
    if hi(i) <= lo(i), continue, end
    if lo(i) > cur_hi
        if cur_hi > cur_lo, L = L + cur_hi - cur_lo; end
        cur_lo = lo(i); cur_hi = hi(i);
    else
        cur_hi = max(cur_hi, hi(i));
    end
end
if cur_hi > cur_lo, L = L + cur_hi - cur_lo; end
end

function [uncovered, margin] = lane_cover(yc, Z, Ty, blk, bed_y)
% Bed width (0..bed_y) not seen by either camera on a plane Z below the lenses, with bar shadows.
% margin = how far the union of the two raw footprints reaches past the nearer bed edge (cm).
vis = zeros(8, 2);
r = 0;
for c = 1:2
    iv = reshape(blk(c, :, :), 3, 2);
    [~, o] = sort(iv(:, 1));
    iv = iv(o, :);
    cur = -Ty;
    for k = 1:3
        a = max(iv(k, 1), -Ty); bb = min(iv(k, 2), Ty);
        if bb > a
            if a > cur
                r = r + 1; vis(r, :) = yc(c) + Z * [cur, a];
            end
            cur = max(cur, bb);
        end
    end
    if Ty > cur
        r = r + 1; vis(r, :) = yc(c) + Z * [cur, Ty];
    end
end
uncovered = bed_y - union_len(vis(1:8, :), bed_y, 0);
margin = min(0 - (yc(1) - Z * Ty), (yc(2) + Z * Ty) - bed_y);  % > 0: past both edges
end

function c = clip(iv, top)
c = [min(max(iv(1), 0), top), min(max(iv(2), 0), top)];
end
