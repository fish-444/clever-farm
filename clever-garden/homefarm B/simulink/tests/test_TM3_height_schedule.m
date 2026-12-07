function r = test_TM3_height_schedule()
%TEST_TM3 M3 picks the plan per plant height: constructed case where M2 wins at low plants, M1 at tall.
% Candidate table (constructed): plant 2 cm: M2 score 0.8 vs M1 0.5; plant 15 cm: M1 0.7 vs M2 0.4;
% plant 10 cm: only M2 passes; plant 5 cm: nothing passes, the M2 row with fewer failing rules wins.
plant_cm = [2 2 15 15 10 10 5 5]';
mode = [1 2 1 2 1 2 2 2]';
pass = [1 1 1 1 0 1 0 0]';
score = [0.5 0.8 0.7 0.4 NaN 0.6 NaN NaN]';
n_fail = [0 0 0 0 2 0 3 1]';
sigma_z_pass_cm = [0.3 0.2 0.3 0.4 0.9 0.3 0.9 0.8]';
dx_cm = [NaN 6 NaN 9 NaN 8 7 5]';
T = table(plant_cm, mode, pass, score, n_fail, sigma_z_pass_cm, dx_cm);
M = hfb_m3_choose(T, true);
ok1 = isequal(M.plant_cm', [2 5 10 15]) && isequal(M.mode', [2 2 2 1]) && isequal(M.dx_cm(2), 5);
M0 = hfb_m3_choose(T, false);        % cameras cannot be rotated: M1 rows are not candidates
ok2 = isequal(M0.mode', [2 2 2 2]) && M0.pass(4) == 1 && M0.score(4) == 0.4;
ok3 = isequal(M.n_pass', [2 0 1 2]);      % passing candidates per plant height (rotation allowed)
pass_all = ok1 && ok2 && ok3;
r = struct('id', 'T-M3', 'pass', pass_all, 'detail', sprintf( ...
    'rotation allowed: modes per plant height %s (want 2 2 2 1), dx at 5 cm %g (want 5); rotation not allowed: %s (want 2 2 2 2); passing counts %s (want 2 0 1 2)', ...
    mat2str(M.mode'), M.dx_cm(2), mat2str(M0.mode'), mat2str(M.n_pass')));
end
