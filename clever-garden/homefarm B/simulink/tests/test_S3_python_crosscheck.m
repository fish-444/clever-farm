function r = test_S3_python_crosscheck()
%TEST_S3 Cross-check with Python tier1.py on 20 shared cases (CSV in, CSV out).
%   Writes  tests/shared_cases_in.csv          inputs (fixed seed)
%           tests/shared_cases_matlab_out.csv  hfb_geometry outputs
%   Reads   tests/shared_cases_python_out.csv  written by tier1.py from shared_cases_in.csv,
%           same columns as the MATLAB output. Pass: max relative difference <= 1 %.
%   If the Python file is missing the test is 'pending' (pass = NaN).
here = fileparts(mfilename('fullpath'));
P = hfb_params();
rng(P.search.seed, 'twister');
n = 20;
C = table();
C.case_id = (1:n)';
C.s_y_cm = randi([8 22], n, 1);
C.dx_cm = randi([3 15], n, 1);
C.H_cm = 25 + 5 * randi([0 7], n, 1);
C.h_plant_cm = P.search.plant_heights_cm(randi(4, n, 1))';
C.tilt13_deg = 5 * randi([0 7], n, 1);
C.n_shots = randi([2 6], n, 1);
C.fov_preset = randi([1 2], n, 1);
C.fov_scale = 0.9 + 0.1 * randi([0 2], n, 1);
C.h_bar_cm = randi([0 10], n, 1);
C.bar_width_cm = randi([1 4], n, 1);
C.bar_thickness_cm = 0.5 * randi([1 4], n, 1);
C.sag_mm = randi([0 3], n, 1);
writetable(C, fullfile(here, 'shared_cases_in.csv'));
cols = {'fx', 'fy', 'wx_top', 'wy_top', 'overlap_top', 'disp_top_px', 'scale', 'sigma_z_top', ...
    'sigma_z_rail', 'cross_disp_px', 'bar_frac_max', 'uncovered_top_cm', 'uncovered_rail_cm', ...
    'x_stereo_cov', 'x_mono_cov'};
O = table(); O.case_id = C.case_id;
for c = 1:numel(cols), O.(cols{c}) = zeros(n, 1); end
for i = 1:n
    G = P.geo;
    G.fov_preset = C.fov_preset(i); G.fov_scale = C.fov_scale(i); G.h_bar_cm = C.h_bar_cm(i);
    G.bar_width_cm = C.bar_width_cm(i); G.bar_thickness_cm = C.bar_thickness_cm(i); G.sag_mm = C.sag_mm(i);
    g = hfb_geometry(C.s_y_cm(i), C.dx_cm(i), C.H_cm(i), C.h_plant_cm(i), C.tilt13_deg(i), C.n_shots(i), G);
    for c = 1:numel(cols), O.(cols{c})(i) = g.(cols{c}); end
end
writetable(O, fullfile(here, 'shared_cases_matlab_out.csv'));
py = fullfile(here, 'shared_cases_python_out.csv');
if ~isfile(py)
    r = struct('id', 'S3', 'pass', NaN, 'detail', ...
        'pending: tier1.py not present; shared_cases_in.csv and shared_cases_matlab_out.csv written');
    return
end
Q = readtable(py);
worst = 0; where = '';
for c = 1:numel(cols)
    a = O.(cols{c}); b = Q.(cols{c});
    d = abs(a - b) ./ max(abs(a), 1e-6);
    d(isnan(a) & isnan(b)) = 0;
    [m, k] = max(d);
    if m > worst, worst = m; where = sprintf('%s case %d', cols{c}, k); end
end
r = struct('id', 'S3', 'pass', worst <= 0.01, 'detail', sprintf('max rel diff %.3g at %s', worst, where));
end
