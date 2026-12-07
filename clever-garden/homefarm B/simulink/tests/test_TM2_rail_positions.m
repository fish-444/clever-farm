function r = test_TM2_rail_positions()
%TEST_TM2 M2 coverage along x needs ceil of the hand-calculated number of positions.
% M2 (long side along y): wx = 27.463 cm at H 40 (see T-M1). N stops spaced dx, centred on the 50 cm bed,
% the stereo pair of stops i, i+1 covers [x(i+1) - wx/2, x(i) + wx/2]. The bed is covered when
%   (N - 3) * dx >= 50 - wx   (first and last pair reach the bed ends)  and  dx <= wx / 2  (pairs touch)
%   => N_min = ceil(3 + (50 - wx) / dx).   dx 6 -> 7, dx 8 -> 6, dx 13 -> 5
P = hfb_params();
G = P.geo; G.fov_preset = 1; G.fov_scale = 1; G.sag_mm = 0;
dxs = [6 8 13];
wx = 2 * 40 * 360 / 1048.69;
hand = ceil(3 + (50 - wx) ./ dxs);
got = zeros(size(dxs));
for i = 1:numel(dxs)
    for N = 2:8
        g = hfb_geometry(10, dxs(i), 40, 10, 0, N, G);
        if g.x_stereo_cov >= 0.9999, got(i) = N; break, end
    end
end
% the eval function agrees on the stereo coverage at the minimal N (bed width fully seen by some camera)
e = hfb_modes_eval(2, 10, 40, 8, 6, P, [], 10);
e5 = hfb_modes_eval(2, 10, 40, 8, 5, P, [], 10);
pass = isequal(got, hand) && e.stereo_cov_top > 0.999 && e5.stereo_cov_top < 0.999;
r = struct('id', 'T-M2', 'pass', pass, 'detail', sprintf('dx %s: hand N %s, geometry N %s; dx 8: N 6 stereo %.4f, N 5 stereo %.4f', ...
    mat2str(dxs), mat2str(hand), mat2str(got), e.stereo_cov_top, e5.stereo_cov_top));
end
