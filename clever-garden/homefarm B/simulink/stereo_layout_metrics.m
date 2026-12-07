function m = stereo_layout_metrics(frame_above_top, plant_h, off_x, off_y, fov_diag, P) %#codegen
% Same closed-form metrics as ../analytic_search.py (view-only copy; Python is the reference).
% Cameras sit at plate centre -+ (off_x, off_y); the frame sits frame_above_top above the plant top.
% P = [res_x res_y bed_x bed_y sigma_d_px num_disparities sigma_z_max_cm min_off_y downscales...]
% m = [baseline_cm disp_top_px downscale overlap_top overlap_rail sigma_z_top_cm sigma_z_rail_cm pass]
%     downscale 0 = max disparity fits at no downscale; sigma NaN then. Lengths cm, angles deg.
res = [P(1) P(2)];
bed = [P(3) P(4)];
off = [abs(off_x) abs(off_y)];
f = hypot(res(1), res(2)) / 2 / tand(fov_diag / 2);
baseline = max(2 * hypot(off(1), off(2)), 1e-6);
dist_top = max(frame_above_top, 0.1);
dist_rail = dist_top + plant_h;
disp_top = f * baseline / dist_top;
scale = 0;
for i = 9:numel(P)
    if disp_top * P(i) <= P(6)
        scale = P(i);
        break
    end
end
sz_top = NaN;
sz_rail = NaN;
pass = double(off(2) >= P(8));  % clear of the middle lamp bar
if scale > 0
    k = P(5) / (f * scale * baseline);
    sz_top = dist_top^2 * k;
    sz_rail = dist_rail^2 * k;
    pass = double(pass && sz_rail <= P(7));
else
    pass = 0;
end
m = [baseline, disp_top, scale, overlap(dist_top, f, res, off, bed), ...
     overlap(dist_rail, f, res, off, bed), sz_top, sz_rail, pass];
end

function r = overlap(dist, f, res, off, bed)
% share of the bed seen by both cameras on a plane dist below them
r = 1;
for a = 1:2
    half = dist * res(a) / 2 / f;
    lo = max(0, bed(a) / 2 + off(a) - half);
    hi = min(bed(a), bed(a) / 2 - off(a) + half);
    r = r * max(0, hi - lo) / bed(a);
end
end
