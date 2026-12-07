function r = test_TM1_fixed_footprint()
%TEST_TM1 M1 (fixed cameras, long side along x) at H = 40 cm reproduces the hand-calculated footprint.
% Hand values (nominal FOV = pinhole from 70 deg diagonal on 1280 x 720, lens 40 cm above the plant top):
%   f = hypot(1280,720)/2 / tan(35 deg) = 1048.69 px
%   wx = 2*40*640/1048.69 = 48.823 cm (long side along x), wy = 2*40*360/1048.69 = 27.463 cm
%   cameras at y = 10 and 20 (s_y 10), footprints y -3.732..23.732 and 6.268..33.732 -> both: 17.463 cm
%   x share of the 50 cm bed = 48.823/50 = 0.97646;  stereo share of the 50 x 30 bed = 0.97646*17.463/30 = 0.56841
%   cross-lane disparity fy*s_y/Z = 1048.69*10/40 = 262.17 px -> downscale 0.25 (65.5 px <= 128)
%   cross-lane baseline 10 cm, match sigma 40^2*0.5/(1048.69*0.25*10) = 0.30514 cm
P = hfb_params();
G = P.geo; G.long_side_along_x = 1; G.fov_preset = 1; G.fov_scale = 1; G.sag_mm = 0;
g = hfb_geometry(10, 8, 40, 10, 0, 4, G);
e = hfb_modes_eval(1, 10, 40, 0, 1, P, [], 10);
want = [48.823, 27.463, 0.97646, 17.463, 0.56841, 262.17, 0.30514];
got = [g.wx_top, g.wy_top, g.x_fixed_cov_top, g.y_both_top_cm, e.stereo_cov_top, g.cross_disp_px, e.sigma_match_cm];
rel = abs(got - want) ./ want;
pass = all(rel <= 2e-3) && g.cross_scale == 0.25 && e.scale == 0.25 && e.mode == 1 && e.n_images == 2 && e.session_s > 0;
r = struct('id', 'T-M1', 'pass', pass, 'detail', sprintf( ...
    'wx %.3f wy %.3f x share %.5f y both %.3f stereo %.5f disp %.2f px scale %g match sigma %.5f; max rel %.1e; M1 passes at H 40 / plant 10: %d (%s)', ...
    got(1:4), got(5), got(6), e.scale, got(7), max(rel), e.pass, e.fail));
end
