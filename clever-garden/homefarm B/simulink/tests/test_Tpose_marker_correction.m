function r = test_Tpose_marker_correction()
%TEST_TPOSE With marker correction on, the depth error from pose noise is lower than without.
% Hand values, M2 at H 40, dx 8, plant 10 (Z = 40 cm), pos_err_sd 2 mm, rail rotation sd 0.1 deg,
% marker residual 0.3 mm and 0.02 deg (two independent stops: x sqrt(2)):
%   no correction: baseline sd 0.28284 cm -> Z*sb/dx = 1.4142 cm;  rotation 0.14142 deg = 2.4683e-3 rad -> Z^2*d/dx = 0.49366 cm;  hypot 1.4979 cm
%   marker:        baseline sd 0.042426 cm -> 0.21213 cm;           rotation 0.028284 deg = 4.9366e-4 rad -> 0.098732 cm;          hypot 0.23399 cm
% M1: only drift 0.02 deg, the same with or without markers: Z^2*tan(d)/s_y = 1600*3.4907e-4/10 = 0.055851 cm
P = hfb_params();
e2 = hfb_modes_eval(2, 10, 40, 8, 6, P, [], 10);
e1 = hfb_modes_eval(1, 10, 40, 0, 1, P, [], 10);
want = [1.4979, 0.23399, 0.055851];
got = [e2.depth_err_cm_nocorr, e2.depth_err_cm_marker, e1.depth_err_cm_marker];
rel = abs(got - want) ./ want;
pass = all(rel <= 2e-3) && e2.depth_err_cm_marker < e2.depth_err_cm_nocorr && ...
    e2.disp_err_px_marker < e2.disp_err_px_nocorr && e2.sigma_z_marker_cm < e2.sigma_z_nocorr_cm && ...
    e1.depth_err_cm_marker == e1.depth_err_cm_nocorr;
r = struct('id', 'T-pose', 'pass', pass, 'detail', sprintf( ...
    'M2 depth error no correction %.4f cm, with markers %.4f cm; disparity error %.3f -> %.3f px; sigma_z %.3f -> %.3f cm; M1 drift %.5f cm (same both ways); max rel %.1e', ...
    got(1), got(2), e2.disp_err_px_nocorr, e2.disp_err_px_marker, e2.sigma_z_nocorr_cm, e2.sigma_z_marker_cm, got(3), max(rel)));
end
