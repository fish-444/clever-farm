function r = test_S2_manual_table()
%TEST_S2 Footprints reproduce the build manual overlap table for its old layout:
%   two cameras at bed centre -+ (10, 5) cm, 60 x 47 deg view, plane = rail,
%   lens 30/40/50/60 cm above the rail -> 16/43/76/~100 % of the 50 x 30 bed seen by both.
%   Pass: within 3 %p. Footprints come from hfb_geometry (manual FOV preset).
P = hfb_params();
G = P.geo; G.fov_preset = 2; G.fov_scale = 1; G.sag_mm = 0;
G.long_side_along_x = 1;   % the manual table is for its old layout (long side along x); default is 0 since 2026-11-21
dist = [30 40 50 60]; want = [0.16 0.43 0.76 1.00];
got = zeros(size(dist));
off = [10 5]; bed = [G.bed_x_cm G.bed_y_cm];
for i = 1:numel(dist)
    g = hfb_geometry(14, 8, dist(i), 0, 0, 2, G);       % h_plant 0: plant top = rail
    w = [g.wx_rail g.wy_rail];
    ratio = 1;
    for a = 1:2
        lo = max(0, bed(a) / 2 + off(a) - w(a) / 2);
        hi = min(bed(a), bed(a) / 2 - off(a) + w(a) / 2);
        ratio = ratio * max(0, hi - lo) / bed(a);
    end
    got(i) = ratio;
end
pass = all(abs(got - want) <= 0.03);
r = struct('id', 'S2', 'pass', pass, 'detail', sprintf('got %s want %s', mat2str(round(got, 3)), mat2str(want)));
end
