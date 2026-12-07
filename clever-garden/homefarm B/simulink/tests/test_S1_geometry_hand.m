function r = test_S1_geometry_hand()
%TEST_S1 Geometry function vs hand calculation at H = 40 cm, nominal FOV (pinhole from 70 deg diag).
% Case A (the 2026-11-20 hand values; pinned to that layout: long side along x, bars y 0/15/30):
%   f = hypot(1280,720)/2 / tan(35 deg) = 734.30 / 0.700208 = 1048.69 px
%   wx = 2*40*640/1048.69 = 48.823 cm, wy = 2*40*360/1048.69 = 27.463 cm
%   disparity dx 8: d = 1048.69*8/40 = 209.74 px -> downscale 0.5 (104.9 <= 128)
%   sigma_z = 40^2 * 0.5 / (1048.69*0.5*8) = 0.19071 cm
%   bar in view (bar width 2, thickness 0, h_bar 20, s_y 14 -> cam01 at y 8, bar 2 at e = +7):
%     v from 6/20 = 0.30 to 8/20 = 0.40, image half height tan = 360/1048.69 = 0.34329
%     fraction = (0.34329 - 0.30) / (2*0.34329) = 0.06305;  bar 1 at e = -8: |e|-b = 7 > 6.87 -> 0
%   same with h_bar 17: |e|-b = 6 > 17*0.34329 = 5.84 -> fraction 0
% Case B (owner 2026-11-21 defaults: image long side along y, bars y 5/15/25; hand, 2026-11-21):
%   wx = 2*40*360/1048.69 = 27.463 cm (rail direction now short side), wy = 48.823 cm, fx = 1048.69
%   bar view, h_bar 20, half height tan = 640/1048.69 = 0.61029: bar 2 (e = +7) 0.30..0.40,
%   bar 1 (e = -3) 0.10..0.20, bar 3 (e = +17) from 0.80 -> outside -> fraction 0.20/1.22058 = 0.16386
% Case C (timed rail, pos_err_sd 2 mm, layout of case A): sigma_dx = sqrt(2)*0.2 = 0.28284 cm
%   overlap_top_min = 1 - (8 + 0.56569)/48.823 = 0.82456; disp_pos_sd = 1048.69*0.28284/40 = 7.4153 px
P = hfb_params();
G = P.geo; G.fov_preset = 1; G.fov_scale = 1; G.sag_mm = 0;
GA = G; GA.long_side_along_x = 1; GA.bar_y_cm = [0 15 30]; GA.pos_err_sd_mm = 2;
g = hfb_geometry(14, 8, 40, 10, 0, 4, GA);
G2 = GA; G2.h_bar_cm = 20; G2.bar_thickness_cm = 0; G2.bar_width_cm = 2;
g2 = hfb_geometry(14, 8, 40, 10, 0, 4, G2);
G3 = G2; G3.h_bar_cm = 17;
g3 = hfb_geometry(14, 8, 40, 10, 0, 4, G3);
want = [1048.69, 48.823, 27.463, 209.74, 0.19071, 0.82456, 7.4153];
got = [g.fx, g.wx_top, g.wy_top, g.disp_top_px, g.sigma_z_top, g.overlap_top_min, g.disp_pos_sd_px];
GB = G; GB.h_bar_cm = 20; GB.bar_thickness_cm = 0; GB.bar_width_cm = 2;
gb = hfb_geometry(14, 8, 40, 10, 0, 4, GB);
wantB = [27.463, 48.823, 1048.69, 0.16386];
gotB = [gb.wx_top, gb.wy_top, gb.fx, gb.bar_frac(1)];
rel = abs([got gotB] - [want wantB]) ./ [want wantB];
bar_err = [abs(g2.bar_frac(1) - 0.06305), abs(g3.bar_frac(1))];
pass = all(rel <= 1e-3) && all(bar_err <= 1e-3) && g.scale == 0.5 && ...
    P.geo.long_side_along_x == 0 && isequal(P.geo.bar_y_cm, [5 15 25]);
r = struct('id', 'S1', 'pass', pass, 'detail', sprintf( ...
    ['A: f %.2f wx %.3f wy %.3f d %.2f sz %.5f ov_min %.5f dsd %.4f; bar h20 %.5f, h17 %.5f; ' ...
     'B (long side y, bars 5/15/25): wx %.3f wy %.3f f %.2f bar %.5f; max rel %.1e'], ...
    got, g2.bar_frac(1), g3.bar_frac(1), gotB, max(rel)));
end
