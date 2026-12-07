function r = hfb_modes_eval(mode, hp, H, dx, N, P, tm, s_y)
%HFB_MODES_EVAL One capture-mode case: acquisition, pose error, preprocessing metrics and pass rules.
%   r = hfb_modes_eval(mode, hp, H, dx, N, P, tm, s_y)
%   mode  1 = M1 fixed cameras, image long side along x, cross-lane pair, no motion
%         2 = M2 / M3 hardware: rail along x, image long side along y, along-rail pairs
%   hp    plant top above the pot rail (cm);  H lens height above the plant top (cm)
%   dx, N shot spacing (cm) and number of positions (mode 2; ignored for mode 1)
%   tm    timing struct from the Simulink run (session_s, resid_max_mm, violations), mode 2 only
%   s_y   lane spacing between the cameras (cm)
%   Geometry comes from hfb_geometry (mode differences are parameters: long_side_along_x, pair type,
%   positions). Image acquisition, calibration and preprocessing only; no plant analysis.
%   Pass rules (declared 2026-11-27, all _validated false): see r.fail (strings joined by '; ').
%   Lengths cm, angles deg, disparity px, sigma cm, time s.
G = P.geo;
tilt = P.led.tilt_home_deg;                   % bars at home during a session (homefarm.A interlock)
if mode == 1
    G.long_side_along_x = 1;
    dx_g = 1; N_g = 2;                        % unused by the cross-lane pair
else
    dx_g = dx; N_g = N;
end
g = hfb_geometry(s_y, dx_g, H, hp, tilt, N_g, G);
bed = [G.bed_x_cm, G.bed_y_cm];
y_any_top = bed(2) - g.uncovered_top_cm;
y_any_rail = bed(2) - g.uncovered_rail_cm;

r = struct('mode', mode, 'plant_cm', hp, 'H_cm', H, 'lens_cm', H + hp, 'dx_cm', NaN, 'N', 1, 's_y_cm', s_y);
fail = strings(0);

% ---- acquisition ----------------------------------------------------------------------------
if mode == 1
    n_img = 2;
    xs_img = G.fixed_x_cm;                    % image centres along x, both cameras at the same x
    r.mono_cov_top = g.x_fixed_cov_top * y_any_top / bed(2);
    r.mono_cov_rail = g.x_fixed_cov_rail * y_any_rail / bed(2);
    r.stereo_cov_top = g.x_fixed_cov_top * g.y_both_top_cm / bed(2);
    r.stereo_cov_rail = g.x_fixed_cov_rail * g.y_both_rail_cm / bed(2);
    r.pair_overlap_top = g.cross_overlap;
    r.disp_px = g.cross_disp_px; r.scale = g.cross_scale; r.disp_scaled_px = g.cross_disp_scaled_px;
    r.sigma_match_cm = g.cross_sigma_z_scaled;
    baseline = s_y; fpair = g.fy;
    r.rect_valid_top_pct = 100 * max(g.cross_overlap, 0);
    r.session_s = 2 * P.motion.capture_s + P.motion.cam_gap_s;   % cam01, gap, cam02; nothing moves
    r.violations = 0; r.resid_max_mm = 0; fits = true; why_fit = '';
    r.seams_total = 0; r.seam_overlap_x_cm = NaN; r.seam_overlap_x_worst_cm = NaN; r.seam_overlap_y_cm = NaN;
    disp_spread = 0;
else
    r.dx_cm = dx; r.N = N;
    [plan_x, plan_n, ~, fits, why_fit] = hfb_plan(dx, N, P);
    n_img = 2 * plan_n;
    xs_img = plan_x(1:plan_n);
    r.mono_cov_top = g.x_mono_cov * y_any_top / bed(2);
    r.mono_cov_rail = g.x_mono_cov_rail * y_any_rail / bed(2);
    % along-rail pairs of the same camera; both cameras share the x union, so area = x share * y union
    r.stereo_cov_top = g.x_stereo_cov * y_any_top / bed(2);
    r.stereo_cov_rail = g.x_stereo_cov_rail * y_any_rail / bed(2);
    r.pair_overlap_top = g.overlap_top;
    r.disp_px = g.disp_top_px; r.scale = g.scale; r.disp_scaled_px = g.disp_top_scaled_px;
    r.sigma_match_cm = g.sigma_z_top;
    baseline = dx; fpair = g.fx;
    r.rect_valid_top_pct = 100 * max(g.overlap_top, 0);
    if isempty(tm)
        r.session_s = NaN; r.violations = NaN; r.resid_max_mm = NaN;
    else
        r.session_s = tm.session_s; r.violations = tm.violations; r.resid_max_mm = tm.resid_max_mm;
    end
    % mosaic: N-1 pairs per camera, joined along x; the two cameras are joined along y
    r.seams_total = max(plan_n - 2, 0) + 1;
    r.seam_overlap_x_cm = ternary(plan_n >= 3, g.wx_top - 2 * dx, NaN);
    r.seam_overlap_x_worst_cm = ternary(plan_n >= 3, g.wx_top - 2 * (dx + 2 * g.sigma_dx_cm), NaN);
    r.seam_overlap_y_cm = g.y_both_top_cm;
    disp_spread = g.disp_pos_sd_px;
end
r.fits = fits;
r.n_images = n_img;
r.data_mb = n_img * G.jpeg_mb;
r.disp_spread_sd_px = disp_spread;
r.res_step_seam_pct = 0;                      % pinhole model: equal pitch at equal depth, one downscale per plan

% ---- ground resolution at the plant top (mm per pixel) --------------------------------------
r.mm_px_top_min = 10 * g.Z_top / g.fx;        % nadir
r.mm_px_top_max = r.mm_px_top_min * (1 + g.Tx^2 + g.Ty^2);   % image corner, radial direction
r.bar_frac_max = g.bar_frac_max;

% ---- pose error and depth sigma, without and with marker correction -------------------------
pe0 = hfb_pose_error(mode, g, G, baseline, fpair, r.sigma_match_cm, s_y, false);
pe1 = hfb_pose_error(mode, g, G, baseline, fpair, r.sigma_match_cm, s_y, true);
r.disp_err_px_nocorr = pe0.disp_err_px;   r.depth_err_cm_nocorr = pe0.depth_err_cm;
r.disp_err_px_marker = pe1.disp_err_px;   r.depth_err_cm_marker = pe1.depth_err_cm;
r.sigma_z_nocorr_cm = pe0.sigma_total_cm; r.sigma_z_marker_cm = pe1.sigma_total_cm;
r.sigma_z_pass_cm = pe1.sigma_total_cm;       % M1: drift only; M2/M3: marker corrected

% ---- markers visible per image --------------------------------------------------------------
[mk_min, mk_mean] = marker_visibility(g, G, xs_img);
r.markers_min = mk_min; r.markers_mean = mk_mean;

% ---- height map and matcher ----------------------------------------------------------------
matcher_ok = r.scale > 0;
if mode == 2 && matcher_ok
    matcher_ok = (r.disp_px + 2 * disp_spread) * r.scale <= G.num_disparities;
end
r.matcher_ok = matcher_ok;
r.height_map_pct = 100 * r.stereo_cov_top * matcher_ok;

% ---- pass rules -----------------------------------------------------------------------------
if r.stereo_cov_top < G.cover_frac_min
    fail(end + 1) = sprintf('stereo pair covers %.1f %% of the bed at the plant top (< %.1f %%)', 100 * r.stereo_cov_top, 100 * G.cover_frac_min);
end
if r.scale == 0
    fail(end + 1) = sprintf('disparity %.0f px > D_max at every downscale', r.disp_px);
elseif ~matcher_ok
    fail(end + 1) = 'disparity + 2 sd (stop error) above D_max at the chosen downscale';
end
if isnan(r.sigma_z_pass_cm) || r.sigma_z_pass_cm > G.sigma_z_max_cm
    fail(end + 1) = sprintf('sigma_z %.2f cm > %.2f cm', r.sigma_z_pass_cm, G.sigma_z_max_cm);
end
if r.bar_frac_max > G.bar_view_frac_max
    fail(end + 1) = sprintf('LED bar blocks %.0f %% of the image', 100 * r.bar_frac_max);
end
if r.markers_min < G.min_visible_for_pose
    fail(end + 1) = sprintf('markers visible %d < %d in some image', r.markers_min, G.min_visible_for_pose);
end
if ~isnan(r.violations) && r.violations > 0
    fail(end + 1) = sprintf('%d interlock violations', r.violations);
end
if ~lanes_ok(s_y, G)
    fail(end + 1) = 'a camera is outside its lane between the LED bars';
end
if mode == 2
    if ~fits, fail(end + 1) = string(why_fit); end
    if g.overlap_top_min < G.overlap_min
        fail(end + 1) = sprintf('along-rail overlap %.2f (worst with stop error) < %.2f', g.overlap_top_min, G.overlap_min);
    end
    if ~isnan(r.resid_max_mm) && r.resid_max_mm > P.motion.settle_tol_mm
        fail(end + 1) = 'residual vibration above bound at capture';
    end
    if isempty(tm) && fits && isempty(fail)
        fail(end + 1) = 'not timed';          % marks a geometry-passing plan that still needs its timing run
    end
end
r.pass = isempty(fail);
r.n_fail = numel(fail);
r.fail = strjoin(fail, '; ');
end

% ============================================================================================
function [mn, mean_n] = marker_visibility(g, G, xs_img)
% Bed markers (z = 0, on both long edges outside the pot rows) whose whole square is inside the image
% and not behind an LED bar, counted per image (camera x stop). Returns the minimum and the mean.
xm = G.marker_x0_cm + (0:G.marker_n - 1) * G.marker_pitch_cm;
hs = G.marker_size_cm / 2;
counts = zeros(2, numel(xs_img));
for c = 1:2
    bc = reshape(g.blk(c, :, :), 3, 2);
    for j = 1:numel(xs_img)
        in_x = abs(xm - xs_img(j)) + hs <= g.wx_rail / 2;
        n = 0;
        for ys = G.marker_y_cm(:)'
            lo = (ys - hs - g.yc(c)) / g.Z_rail; hi = (ys + hs - g.yc(c)) / g.Z_rail;
            ok = lo >= -g.Ty && hi <= g.Ty;
            for k = 1:3
                if bc(k, 2) > bc(k, 1) && hi > bc(k, 1) && lo < bc(k, 2), ok = false; end
            end
            if ok, n = n + sum(in_x); end
        end
        counts(c, j) = n;
    end
end
mn = min(counts(:)); mean_n = mean(counts(:));
end

function ok = lanes_ok(s_y, G)
% cam01 in lane 1 (bar 1 .. bar 2), cam02 in lane 2 (bar 2 .. bar 3), each with a margin to the bars.
yc = G.bar_y_cm(2) + [-s_y / 2, s_y / 2];
m = G.cam_lane_margin_cm;
ok = yc(1) >= G.bar_y_cm(1) + m && yc(1) <= G.bar_y_cm(2) - m && ...
     yc(2) >= G.bar_y_cm(2) + m && yc(2) <= G.bar_y_cm(3) - m;
end

function v = ternary(c, a, b)
if c, v = a; else, v = b; end
end
