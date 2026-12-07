function run_capture_modes(opts)
%RUN_CAPTURE_MODES Compare three capture modes: M1 fixed, M2 rail, M3 height-adaptive (2026-11-27).
%   run_capture_modes()                 full run (Simulink timing for every rail plan that passes geometry)
%   run_capture_modes(struct('dry', true, 'skip_views', true))   quick pipeline check, estimated times
%   Scope: image acquisition, calibration and preprocessing only (no plant analysis).
%   Output: results/<run_id>_modes/ compare.csv, m3_schedule.csv, candidates.csv, timing.csv,
%   calib_steps.csv, calib_effort.csv, sensitivity.csv, best.md (Korean), run_log.txt, meta.json, figures/.
%   Scores say "best within the searched ranges", never "optimal".
if nargin < 1, opts = struct(); end
dry = isfield(opts, 'dry') && opts.dry;
skip_views = isfield(opts, 'skip_views') && opts.skip_views;
here = fileparts(mfilename('fullpath'));
addpath(here);
[P, ~, Gd] = hfb_params();
run_id = [datestr(now, 'yyyymmdd_HHMMSS') '_modes']; %#ok<TNOW1,DATST>
out_dir = fullfile(here, 'results', run_id);
fig_dir = fullfile(out_dir, 'figures');
mkdir(fig_dir);

% ---------------- declared before the run ----------------
W0 = purpose_presets('top_height');
W = struct('sigma_z', P.modes.w_scale * W0.sigma_z, 'overlap', P.modes.w_scale * W0.overlap, ...
    'coverage', P.modes.w_scale * W0.coverage, 'time', P.modes.w_scale * W0.time, ...
    'effort', P.modes.w_effort, 'recal', P.modes.w_recal);
hps = P.search.plant_heights_cm; Hs = Gd.search.H_cm; dxs = Gd.search.dx_cm; Ns = Gd.search.shots;
s_y = P.search.s_y_cm;
n_raises = numel(hps) - 1;
allow_m1 = P.modes.m3_rotate_allowed >= 0.5;
write_run_log(fullfile(out_dir, 'run_log.txt'), run_id, W, P, hps, Hs, dxs, Ns, s_y, allow_m1, dry);
fprintf('run %s (dry %d)\n', run_id, dry);
cache = containers.Map();

% ---------------- calibration table ----------------
[Cal, steps] = hfb_calib_table(P, [2 12 12], n_raises);
[Cal0, ~] = hfb_calib_table(P, [2 12 12], 0);                  % fixed frame: frame never raised
writetable(steps, fullfile(out_dir, 'calib_steps.csv'));

% ---------------- build-rule case: all candidates ----------------
S = spec_grid(hps, Hs, dxs, Ns, s_y);
[T, cache] = eval_specs(P, S, cache, dry, true);
T = add_calib(T, Cal, steps);
T.score = nan(height(T), 1);
for hp = hps
    k = T.plant_cm == hp;
    T.score(k) = hfb_modes_score(T(k, :), W);
end
% M2: one plan (dx, N) for the whole grow cycle
[dx2, N2] = pick_m2_plan(T, hps);
fprintf('M2 plan: dx %g, N %d\n', dx2, N2);
T.is_m2_plan = T.mode == 2 & T.dx_cm == dx2 & T.N == N2;
writetable(T, fullfile(out_dir, 'candidates.csv'));

M1 = pick_rows(T(T.mode == 1, :), hps, true);               % best H per plant height, mode 1 only
M2 = pick_rows(T(T.is_m2_plan, :), hps, true);
M3 = hfb_m3_choose(T, allow_m1);                               % per plant height, over H, dx, N (and M1 if allowed)

% rows per (plant height, H) for compare.csv
cmp = table();
cmp = [cmp; label_rows(T(T.mode == 1, :), 'M1 fixed', 'build_rule')]; %#ok<AGROW>
cmp = [cmp; label_rows(T(T.is_m2_plan, :), 'M2 rail', 'build_rule')]; %#ok<AGROW>
m3_rows = table();
for hp = hps
    for H = Hs
        R = T(T.plant_cm == hp & T.H_cm == H, :);
        if ~allow_m1, R = R(R.mode == 2, :); end
        c = hfb_m3_choose(R, true);
        m3_rows = [m3_rows; c(:, ~ismember(c.Properties.VariableNames, {'n_pass', 'why'}))]; %#ok<AGROW>
    end
end
cmp = [cmp; label_rows(m3_rows, 'M3 height-adaptive', 'build_rule')];

% ---------------- fixed-frame case ----------------
lens1 = M1.lens_cm(M1.plant_cm == max(hps)); lens2 = M2.lens_cm(M2.plant_cm == max(hps));
lens3 = M3.lens_cm(M3.plant_cm == max(hps));
fx_specs = table();
for hp = hps
    fx_specs = [fx_specs; spec_one(1, hp, lens1 - hp, NaN, 1, s_y)]; %#ok<AGROW>
    fx_specs = [fx_specs; spec_one(2, hp, lens2 - hp, dx2, N2, s_y)]; %#ok<AGROW>
    fx_specs = [fx_specs; spec_grid(hp, lens3 - hp, dxs, Ns, s_y, false)]; %#ok<AGROW>
end
fx_specs = unique(fx_specs, 'rows');
[TF, cache] = eval_specs(P, fx_specs, cache, dry, true);
TF = add_calib(TF, Cal0, steps);
TF.score = nan(height(TF), 1);
for hp = hps
    k = TF.plant_cm == hp;
    TF.score(k) = hfb_modes_score(TF(k, :), W);
end
is_m1 = TF.mode == 1 & abs(TF.lens_cm - lens1) < 1e-9;
is_m2 = TF.mode == 2 & TF.dx_cm == dx2 & TF.N == N2 & abs(TF.lens_cm - lens2) < 1e-9;
is_m3 = TF.mode == 2 & abs(TF.lens_cm - lens3) < 1e-9;
F1 = TF(is_m1, :); F2 = TF(is_m2, :); F3 = hfb_m3_choose(TF(is_m3, :), false);
cmp = [cmp; label_rows(F1, 'M1 fixed', 'fixed_frame')];
cmp = [cmp; label_rows(F2, 'M2 rail', 'fixed_frame')];
cmp = [cmp; label_rows(F3, 'M3 height-adaptive', 'fixed_frame')];
writetable(cmp, fullfile(out_dir, 'compare.csv'));

% ---------------- M3 schedule ----------------
sched = table(M3.plant_cm, M3.H_cm, M3.mode, M3.dx_cm, M3.N, M3.scale, M3.pass, M3.score, M3.n_pass, M3.why, ...
    'VariableNames', {'plant_cm', 'H_cm', 'mode', 'dx_cm', 'N', 'downscale', 'pass', 'score', 'n_pass', 'why'});
writetable(sched, fullfile(out_dir, 'm3_schedule.csv'));

% ---------------- calibration effort with the chosen plans ----------------
[Cal, ~] = hfb_calib_table(P, [2, 2 * N2, 2 * max(M3.N(~isnan(M3.N)), [], 'omitnan')], n_raises);
writetable(Cal, fullfile(out_dir, 'calib_effort.csv'));

% ---------------- timing table ----------------
tk = keys(cache);
if ~isempty(tk)
    tv = values(cache);
    Tt = struct2table([tv{:}]');
    writetable(sortrows(Tt, {'N', 'dx_cm'}), fullfile(out_dir, 'timing.csv'));
end

% ---------------- sensitivity ----------------
Sens = sensitivity(P, W, hps, Hs, dxs, Ns, s_y, dx2, N2, Cal, steps, cache, dry);
writetable(Sens, fullfile(out_dir, 'sensitivity.csv'));

% ---------------- figures ----------------
make_figures(fig_dir, P, hps, M1, M2, M3, Cal);
if ~skip_views
    make_views(out_dir, fig_dir, P, M1, M2, M3, s_y);
end

% ---------------- report ----------------
meta = struct('run_id', run_id, 'seed', int64(P.search.seed), 'matlab', version, 'dry', dry, ...
    'params_sha256', file_hash(fullfile(here, 'hfb_params.json')), 'n_candidates', height(T), ...
    'n_pass', sum(T.pass == 1), 'n_sims', double(cache.Count), 'm2_plan_dx', dx2, 'm2_plan_N', N2);
fid = fopen(fullfile(out_dir, 'meta.json'), 'w'); fwrite(fid, jsonencode(meta, 'PrettyPrint', true)); fclose(fid);
write_best_md(fullfile(out_dir, 'best.md'), run_id, P, W, hps, M1, M2, M3, F1, F2, F3, Cal, Cal0, steps, Sens, dx2, N2, allow_m1, dry);
fprintf('results: %s\n', out_dir);
end

% ============================================================================================
function S = spec_one(mode, hp, H, dx, N, s_y)
if isnan(dx), dx = 0; end
S = table(mode, hp, H, dx, N, s_y, 'VariableNames', {'mode', 'hp', 'H', 'dx', 'N', 's_y'});
end

function S = spec_grid(hps, Hs, dxs, Ns, s_y, with_m1)
% mode 1 rows (hp x H) and mode 2 rows (hp x H x dx x N)
if nargin < 6, with_m1 = true; end
[HP, HH] = ndgrid(hps(:), Hs(:));
S1 = table(ones(numel(HP), 1), HP(:), HH(:), zeros(numel(HP), 1), ones(numel(HP), 1), s_y * ones(numel(HP), 1), ...
    'VariableNames', {'mode', 'hp', 'H', 'dx', 'N', 's_y'});
if ~with_m1, S1 = S1([], :); end
[HP, HH, DX, NN] = ndgrid(hps(:), Hs(:), dxs(:), Ns(:));
S2 = table(2 * ones(numel(HP), 1), HP(:), HH(:), DX(:), NN(:), s_y * ones(numel(HP), 1), ...
    'VariableNames', {'mode', 'hp', 'H', 'dx', 'N', 's_y'});
S = [S1; S2];
end

function [T, cache] = eval_specs(P, S, cache, dry, allow_sim)
% Evaluate every spec. Pass 1 without timing finds the rail plans that pass geometry and still need
% their Simulink run; those (dx, N) are simulated once (cached); pass 2 evaluates with timing.
n = height(S);
rows = cell(n, 1);
need = containers.Map();
for i = 1:n
    r = hfb_modes_eval(S.mode(i), S.hp(i), S.H(i), S.dx(i), S.N(i), P, [], S.s_y(i));
    rows{i} = r;
    if S.mode(i) == 2 && r.fail == "not timed"
        key = sprintf('%g_%d', S.dx(i), S.N(i));
        if ~isKey(cache, key) && ~isKey(need, key), need(key) = [S.dx(i), S.N(i)]; end
    end
end
nk = keys(need);
for i = 1:numel(nk)
    v = need(nk{i});
    if allow_sim
        cache(nk{i}) = timing(P, v(1), v(2), dry);
        fprintf('timing %d/%d: dx %g N %d -> %.1f s\n', i, numel(nk), v(1), v(2), cache(nk{i}).session_s);
    end
end
for i = 1:n
    tm = [];
    if S.mode(i) == 2
        key = sprintf('%g_%d', S.dx(i), S.N(i));
        if isKey(cache, key)
            tm = cache(key);
        elseif ~allow_sim && rows{i}.fail == "not timed"
            tm = struct('session_s', NaN, 'violations', 0, 'resid_max_mm', 0);   % sensitivity: timing as nominal
        end
    end
    if S.mode(i) == 2 && ~isempty(tm) || rows{i}.fail == "not timed"
        rows{i} = hfb_modes_eval(S.mode(i), S.hp(i), S.H(i), S.dx(i), S.N(i), P, tm, S.s_y(i));
    end
end
ref = rows{1};
for i = 1:n, rows{i} = orderfields(rows{i}, ref); end
T = struct2table(vertcat(rows{:}));
end

function tm = timing(P, dx, N, dry)
if dry
    v = P.motion.v_dc_cm_s;
    move = (N - 1) * dx / v;
    tm = struct('dx_cm', dx, 'N', N, 'session_s', 2 * move + N * (P.motion.settle_fixed_s + 2 * P.motion.capture_s + P.motion.cam_gap_s), ...
        'resid_max_mm', 0, 'violations', 0);
    return
end
R = hfb_run_struct(P, P.search.s_y_cm, dx, P.search.H_cm, N);
res = hfb_run_once(P, R);
tm = struct('dx_cm', dx, 'N', N, 'session_s', res.session_s, 'resid_max_mm', res.resid_max_mm, 'violations', res.violations);
end

function T = add_calib(T, Cal, steps)
m = T.mode;                                  % 1 -> M1, 2 -> M2 (M3 hardware = M2 hardware, same counts)
T.cycle_actions = Cal.cycle_actions(m);
T.cycle_images = Cal.cycle_images(m);
T.init_actions = Cal.init_actions(m);
T.recal_events = Cal.recal_events(m);
nreq = [sum(steps.M1 == 1); sum(steps.M2 == 1)];
nopt = [sum(steps.M1 == 0.5); sum(steps.M2 == 0.5)];
T.cal_steps_required = nreq(m);
T.cal_steps_optional = nopt(m);
end

function [dx2, N2] = pick_m2_plan(T, hps)
% One (dx, N) for the whole grow cycle: most plant heights passing, then largest sum of the best score
% per height (failing height = 0), then fewest failing rules.
R = T(T.mode == 2, :);
[pl, ~, ig] = unique([R.dx_cm, R.N], 'rows');
key = zeros(size(pl, 1), 3);
for j = 1:size(pl, 1)
    Rj = R(ig == j, :);
    np = 0; ss = 0; nf = 0;
    for hp = hps
        Rh = Rj(Rj.plant_cm == hp, :);
        if any(Rh.pass == 1)
            np = np + 1; ss = ss + max(Rh.score(Rh.pass == 1));
        end
        nf = nf + min(Rh.n_fail);
    end
    key(j, :) = [-np, -ss, nf];
end
[~, o] = sortrows(key);
dx2 = pl(o(1), 1); N2 = pl(o(1), 2);
end

function B = pick_rows(R, hps, allow)
% best row per plant height (over H, and over dx/N if present)
B = table();
for hp = hps
    c = hfb_m3_choose(R(R.plant_cm == hp, :), allow);
    B = [B; c]; %#ok<AGROW>
end
end

function L = label_rows(R, name, case_name)
if isempty(R), L = R; return, end
R = R(:, ~ismember(R.Properties.VariableNames, {'n_pass', 'why', 'is_m2_plan'}));
R.mode_name = repmat(string(name), height(R), 1);
R.case_name = repmat(string(case_name), height(R), 1);
R.plan = strings(height(R), 1);
for i = 1:height(R)
    if R.mode(i) == 1
        R.plan(i) = "fixed";
    else
        R.plan(i) = sprintf('dx%g N%d', R.dx_cm(i), R.N(i));
    end
end
R = movevars(R, {'case_name', 'mode_name', 'plan'}, 'Before', 1);
L = R;
end

% ---------------- sensitivity ----------------
function Sens = sensitivity(P, W, hps, Hs, dxs, Ns, s_y0, dx2, N2, Cal, steps, cache, dry) %#ok<INUSL>
cases = {'nominal', P, s_y0};
for sy = [4 6 8 10 12 14 16]
    if sy ~= s_y0, cases(end + 1, :) = {sprintf('s_y %g cm', sy), P, sy}; end %#ok<AGROW>
end
Q = P; Q.geo.pos_err_sd_mm = 3.5; cases(end + 1, :) = {'stop error 3.5 mm', Q, s_y0}; %#ok<AGROW>
Q = P; Q.geo.fov_scale = 0.9; cases(end + 1, :) = {'FOV -10 %', Q, s_y0}; %#ok<AGROW>
Q = P; Q.geo.fov_scale = 1.1; cases(end + 1, :) = {'FOV +10 %', Q, s_y0}; %#ok<AGROW>
Q = P; Q.geo.rail_rot_sd_deg = 0.3; cases(end + 1, :) = {'rail rotation 0.3 deg', Q, s_y0}; %#ok<AGROW>
Q = P; Q.geo.marker_pose_sd_mm = 1; Q.geo.marker_pose_sd_deg = 0.1; cases(end + 1, :) = {'marker pose 1 mm / 0.1 deg', Q, s_y0}; %#ok<AGROW>
rows = table();
for i = 1:size(cases, 1)
    S = spec_grid(hps, Hs, dxs, Ns, cases{i, 3});
    [T, ~] = eval_specs(cases{i, 2}, S, cache, dry, false);
    for hp = hps
        R = T(T.plant_cm == hp, :);
        for m = 1:3
            if m == 1, Rm = R(R.mode == 1, :);
            elseif m == 2, Rm = R(R.mode == 2 & R.dx_cm == dx2 & R.N == N2, :);
            else, Rm = R(R.mode == 2, :);
            end
            ok = Rm(Rm.pass == 1, :);
            best = NaN; bh = NaN;
            if ~isempty(ok), [best, k] = min(ok.sigma_z_pass_cm); bh = ok.H_cm(k); end
            % failing rule that blocks most of the candidates when nothing passes
            rule = "";
            if isempty(ok), rule = top_rule(Rm); end
            rows = [rows; table(string(cases{i, 1}), m, hp, height(ok), best, bh, rule, ...
                'VariableNames', {'case_name', 'mode', 'plant_cm', 'n_pass', 'best_sigma_z_cm', 'H_at_best_cm', 'main_failing_rule'})]; %#ok<AGROW>
        end
    end
    fprintf('sensitivity %d/%d: %s\n', i, size(cases, 1), cases{i, 1});
end
Sens = rows;
end

function s = top_rule(R)
% most frequent failing-rule family among the rows of R
fam = {'stereo pair covers', 'disparity', 'sigma_z', 'LED bar', 'markers visible', 'interlock', 'outside its lane', ...
    'outside usable rail', 'along-rail overlap', 'residual vibration'};
cnt = zeros(1, numel(fam));
for i = 1:numel(fam), cnt(i) = sum(contains(R.fail, fam{i})); end
[mx, k] = max(cnt);
if mx == 0, s = ""; else, s = string(fam{k}); end
end

% ---------------- figures ----------------
function make_figures(fig_dir, P, hps, M1, M2, M3, Cal)
set(0, 'DefaultFigureVisible', 'off');
picks = {M1, M2, M3}; names = {'M1 fixed', 'M2 rail', 'M3 height-adaptive'};
col = [0.85 0.33 0.1; 0.1 0.45 0.75; 0.2 0.6 0.3];
% 1. sigma_z vs plant height
f = figure('Position', [0 0 800 500]); hold on
for m = 1:3
    R = picks{m};
    plot(R.plant_cm, R.sigma_z_pass_cm, '-', 'Color', col(m, :), 'DisplayName', names{m}, 'LineWidth', 1.2);
    ok = R.pass == 1;
    plot(R.plant_cm(ok), R.sigma_z_pass_cm(ok), 'o', 'Color', col(m, :), 'MarkerFaceColor', col(m, :), 'HandleVisibility', 'off');
    plot(R.plant_cm(~ok), R.sigma_z_pass_cm(~ok), 'o', 'Color', col(m, :), 'HandleVisibility', 'off');
end
yline(P.geo.sigma_z_max_cm, '--k', 'limit', 'HandleVisibility', 'off');
xlabel('plant top height (cm)'); ylabel('\sigma_z at the plant top (cm)'); grid on; legend('Location', 'best');
title('Depth sd of the best case per mode (filled = passes all rules, open = fails; M2/M3 marker corrected)');
exportgraphics(f, fullfile(fig_dir, 'sigma_z_vs_plant_height.png')); close(f);
% 2. coverage maps at the plant top, 2 and 15 cm
f = figure('Position', [0 0 1200 650]);
cm = [0.92 0.92 0.92; 0.75 0.85 1; 0.25 0.65 0.35];
sel = [min(hps), max(hps)];
for a = 1:2
    for m = 1:3
        R = picks{m}; r = R(R.plant_cm == sel(a), :);
        subplot(2, 3, (a - 1) * 3 + m);
        Z = cover_map(r, P);
        imagesc([0 P.geo.bed_x_cm], [0 P.geo.bed_y_cm], Z); set(gca, 'YDir', 'normal'); axis equal tight
        colormap(gca, cm); clim([0 2]);
        title(sprintf('%s, plant %g cm, H %g\n%s, stereo %.0f %%', names{m}, sel(a), r.H_cm, plan_str(r), 100 * r.stereo_cov_top), 'FontSize', 9);
        xlabel('x (cm)'); ylabel('y (cm)');
    end
end
sgtitle('Coverage at the plant top: grey none, blue one image, green stereo pair');
exportgraphics(f, fullfile(fig_dir, 'coverage_maps.png')); close(f);
% 3. calibration effort
f = figure('Position', [0 0 900 450]);
subplot(1, 2, 1);
bar([Cal.init_actions, Cal.recal_actions], 'stacked'); set(gca, 'XTickLabel', {'M1', 'M2', 'M3'});
ylabel('human actions'); legend({'initial', 're-calibration over one cycle'}, 'Location', 'northwest'); grid on;
title('Calibration effort (actions)');
subplot(1, 2, 2);
bar([Cal.init_images, Cal.recal_images], 'stacked'); set(gca, 'XTickLabel', {'M1', 'M2', 'M3'});
ylabel('calibration images'); grid on; title('Calibration images');
exportgraphics(f, fullfile(fig_dir, 'calibration_effort.png')); close(f);
set(0, 'DefaultFigureVisible', 'on');
end

function s = plan_str(r)
if r.mode == 1, s = 'fixed'; else, s = sprintf('dx %g, N %d', r.dx_cm, r.N); end
end

function Z = cover_map(r, P)
% 0 none, 1 one image, 2 stereo pair, on a 0.25 cm grid at the plant top
G = P.geo; if r.mode == 1, G.long_side_along_x = 1; end
dx = r.dx_cm; N = r.N; if r.mode == 1, dx = 1; N = 2; end
g = hfb_geometry(r.s_y_cm, dx, r.H_cm, r.plant_cm, P.led.tilt_home_deg, N, G);
xg = 0.125:0.25:G.bed_x_cm; yg = 0.125:0.25:G.bed_y_cm;
s1 = hfb_y_seen(yg, g.yc(1), g.Z_top, g.Ty, reshape(g.blk(1, :, :), 3, 2));
s2 = hfb_y_seen(yg, g.yc(2), g.Z_top, g.Ty, reshape(g.blk(2, :, :), 3, 2));
if r.mode == 1
    mx = abs(xg - G.fixed_x_cm) <= g.wx_top / 2;
    px = mx; py = s1 & s2; my = s1 | s2;
else
    [plan_x, n] = hfb_plan(r.dx_cm, r.N, P); xs = plan_x(1:n);
    mx = false(size(xg)); px = false(size(xg));
    for i = 1:n
        mx = mx | abs(xg - xs(i)) <= g.wx_top / 2;
        if i < n, px = px | (xg >= xs(i + 1) - g.wx_top / 2 & xg <= xs(i) + g.wx_top / 2); end
    end
    py = s1 | s2; my = py;
end
Z = double(my(:) * mx(:)') + double(py(:) * px(:)');   % rows y, columns x
end

% ---------------- 3D views per mode ----------------
function make_views(out_dir, fig_dir, P, M1, M2, M3, s_y)
hv = 10;
picks = {M1, M2, M3}; tags = {'M1', 'M2', 'M3'};
for m = 1:3
    R = picks{m}; r = R(R.plant_cm == hv, :);
    vd = fullfile(out_dir, ['view_' tags{m}]);
    if ~isfolder(vd), mkdir(vd); end
    if r.mode == 1
        t = (0:0.1:1.4)'; x = P.geo.fixed_x_cm * ones(size(t));
        cap = double(t >= 0.2 & t < 0.7 | t >= 0.9 & t < 1.4);
        sig = table(t, x, cap, 'VariableNames', {'t_s', 'x', 'capturing'});
        shots = 1; dx = 8; plan_x = P.geo.fixed_x_cm; ls = 1;
    else
        Rr = hfb_run_struct(P, s_y, r.dx_cm, r.H_cm, r.N);
        [~, out] = hfb_run_once(P, Rr);
        L = out.logsout; cp = L.get('capturing').Values; t = cp.Time;
        xv = L.get('x').Values; x = interp1(xv.Time, squeeze(xv.Data), t);
        sig = table(t, x, double(squeeze(cp.Data) > 0.5), 'VariableNames', {'t_s', 'x', 'capturing'});
        shots = r.N; dx = r.dx_cm; plan_x = []; ls = P.geo.long_side_along_x;
    end
    writetable(sig, fullfile(vd, 'best_run_signals.csv'));
    cand = table(s_y, dx, r.H_cm, shots, P.led.tilt_home_deg, 1, 'VariableNames', ...
        {'s_y_cm', 'dx_cm', 'H_cm', 'shots', 'tilt13_deg', 'pass'});
    writetable(cand, fullfile(vd, 'candidates.csv'));
    vo = struct('long_side_along_x', ls, 'h_plant', hv, 'tag', sprintf('%s (%s)', tags{m}, plan_str(r)));
    if ~isempty(plan_x), vo.plan_x = plan_x; end
    hfb_view3d(vd, false, vo);
    copyfile(fullfile(vd, 'figures', 'rig_3d.gif'), fullfile(fig_dir, sprintf('rig_%s.gif', tags{m})));
    copyfile(fullfile(vd, 'figures', 'rig_3d.png'), fullfile(fig_dir, sprintf('rig_%s.png', tags{m})));
end
end

% ---------------- logs and report ----------------
function write_run_log(path, run_id, W, P, hps, Hs, dxs, Ns, s_y, allow_m1, dry)
L = strings(0);
a = @(varargin) string(sprintf(varargin{:}));
L(end + 1) = a('run %s  (dry run: %d)  written BEFORE the run, 2026-11-27', run_id, dry);
L(end + 1) = "";
L(end + 1) = "M3 interpretation: for each plant height, a different capture plan (lens height H, shot spacing dx, positions N, downscale) chosen by this search on the M2 hardware.";
L(end + 1) = a('M1-like single-position plans are M3 candidates only if modes.m3_rotate_allowed = 1 (now %d).', allow_m1);
L(end + 1) = "M2 uses one (dx, N) for the whole grow cycle (best over all plant heights); H follows the build rule per plant height.";
L(end + 1) = "";
L(end + 1) = "Score weights (modes.w_scale x purpose_presets('top_height') + two new terms), _validated false:";
L(end + 1) = a('  sigma_z %.3f  overlap %.3f  coverage %.3f  time %.3f  calibration effort %.3f  re-calibrations %.3f  (sum %.3f)', ...
    W.sigma_z, W.overlap, W.coverage, W.time, W.effort, W.recal, W.sigma_z + W.overlap + W.coverage + W.time + W.effort + W.recal);
L(end + 1) = "Terms are min-max normalised over the passing cases of one plant height, all modes together.";
L(end + 1) = "";
L(end + 1) = "Pass rules (all must hold, all _validated false):";
L(end + 1) = a('  1 a stereo pair covers >= %.1f %% of the 50 x 30 cm bed at the plant top', 100 * P.geo.cover_frac_min);
L(end + 1) = "  2 disparity fits the matcher range (128 px) at some downscale (M2/M3: plus 2 sd of the stop error)";
L(end + 1) = a('  3 sigma_z at the plant top <= %.2f cm (M2/M3 with marker correction)', P.geo.sigma_z_max_cm);
L(end + 1) = a('  4 LED bar fraction of an image <= %.0f %%', 100 * P.geo.bar_view_frac_max);
L(end + 1) = a('  5 markers visible in every image >= %d (whole square inside the image, not behind a bar)', P.geo.min_visible_for_pose);
L(end + 1) = "  6 interlock violations = 0";
L(end + 1) = a('  7 cameras inside their lanes (margin %.1f cm)', P.geo.cam_lane_margin_cm);
L(end + 1) = a('  M2/M3 only: plan fits the rail, along-rail overlap with stop error >= %.2f, residual vibration <= %.2f mm', P.geo.overlap_min, P.motion.settle_tol_mm);
L(end + 1) = "";
L(end + 1) = a('grid: plant tops %s cm, H %g..%g, dx %g..%g, N %g..%g, s_y %g cm', mat2str(hps), min(Hs), max(Hs), min(dxs), max(dxs), min(Ns), max(Ns), s_y);
L(end + 1) = a('stop error sd (geo.pos_err_sd_mm) = %g mm (the prompt says 3.5 mm; hfb_params.json has %g; 3.5 is run as a sensitivity case)', P.geo.pos_err_sd_mm, P.geo.pos_err_sd_mm);
L(end + 1) = "resolution: 1280 x 720 only (hfb_params has no 1280 x 800).";
fid = fopen(path, 'w', 'n', 'UTF-8'); fprintf(fid, '%s\n', L); fclose(fid);
end

function h = file_hash(path)
md = java.security.MessageDigest.getInstance('SHA-256');
md.update(uint8(unicode2native(fileread(path), 'UTF-8')));
h = lower(reshape(dec2hex(typecast(md.digest(), 'uint8'))', 1, []));
h = h(1:12);
end

function write_best_md(path, run_id, P, W, hps, M1, M2, M3, F1, F2, F3, Cal, Cal0, steps, Sens, dx2, N2, allow_m1, dry)
a = @(varargin) string(sprintf(varargin{:}));
yn = {'실패', '통과'};
L = strings(0);
L(end + 1) = a('# 홈팜 B 촬영 방식 비교 (M1 고정 / M2 레일 / M3 높이 적응) — %s', run_id);
L(end + 1) = "";
L(end + 1) = "시뮬레이션 추정값이며 실측이 아닙니다. 범위는 영상 획득·보정·전처리까지이고 식물 분석은 하지 않았습니다. '최고'는 모두 **탐색한 범위 안에서**의 값이며 최적이라고 부르지 않습니다. 점수와 통과 기준은 모두 `_validated: false` 입니다.";
if dry, L(end + 1) = "**주의: dry 실행입니다. 세션 시간이 Simulink가 아니라 식으로 추정한 값입니다.**"; end
L(end + 1) = "";
L(end + 1) = "## 0. 이 비교의 정의";
L(end + 1) = "";
L(end + 1) = "| 방식 | 구성 | 영상 방향 | 스테레오 쌍 | 움직임 |";
L(end + 1) = "|---|---|---|---|---|";
L(end + 1) = "| M1 고정 | 두 카메라를 윗 프레임 x = 베드 중앙(25 cm)에 고정 | 긴 변이 x | 교차 레인 (기선 s_y, y 방향) | 없음 |";
L(end + 1) = a('| M2 레일 | 캐리지에 두 카메라, x 레일 | 긴 변이 y | 같은 카메라의 레일 방향 쌍 (기선 dx) | 한 계획 dx %g cm, N %d 곳을 모든 식물 높이에 사용 |', dx2, N2);
L(end + 1) = "| M3 높이 적응 | M2와 같은 하드웨어 | M2와 같음 (카메라 회전 불가가 기본) | 높이마다 고른 계획 | 식물 높이마다 H, dx, N, 축소배율을 다시 고름 |";
L(end + 1) = "";
L(end + 1) = a('카메라는 y = %g, %g cm (s_y %g cm), LED 바 y = 5, 15, 25 cm, 해상도 1280 × 720. 렌즈 높이 = 식물 상단 + H.', 15 - P.search.s_y_cm / 2, 15 + P.search.s_y_cm / 2, P.search.s_y_cm);
L(end + 1) = "";
L(end + 1) = "## 1. 식물 높이별 비교 (프레임을 식물 높이에 맞춰 올리는 경우)";
L(end + 1) = "";
for hp = hps
    L(end + 1) = a('### 식물 상단 %g cm', hp); %#ok<AGROW>
    L(end + 1) = "";
    L(end + 1) = "| 방식 | H cm | 계획 | 스테레오 커버 % (상단/바닥) | mm/px (최소–최대) | σz cm | 세션 s | 이미지 | 보정 단계 (필수/선택) | 재보정/사이클 | 판정 |";
    L(end + 1) = "|---|---|---|---|---|---|---|---|---|---|---|";
    rr = {M1(M1.plant_cm == hp, :), M2(M2.plant_cm == hp, :), M3(M3.plant_cm == hp, :)};
    nm = {'M1', 'M2', 'M3'};
    for m = 1:3
        r = rr{m};
        why = ""; if ~r.pass, why = " — " + r.fail; end
        L(end + 1) = a('| %s | %g | %s | %.0f / %.0f | %.2f–%.2f | %.2f | %.1f | %d | %d / %d | %.1f | %s%s |', nm{m}, r.H_cm, plan_str(r), ...
            100 * r.stereo_cov_top, 100 * r.stereo_cov_rail, r.mm_px_top_min, r.mm_px_top_max, r.sigma_z_pass_cm, ...
            r.session_s, r.n_images, r.cal_steps_required, r.cal_steps_optional, r.recal_events, yn{r.pass + 1}, why); %#ok<AGROW>
    end
    best = best_of(rr, nm);
    L(end + 1) = "";
    L(end + 1) = a('탐색 범위 안 최고: **%s** (점수 %s).', best, strjoin(arrayfun(@(i) sprintf('%s %.3f', nm{i}, rr{i}.score), 1:3, 'UniformOutput', false), ', '));
    L(end + 1) = "";
end
L(end + 1) = "### 전체";
L(end + 1) = "";
np = [sum(M1.pass == 1), sum(M2.pass == 1), sum(M3.pass == 1)];
ms = [mean(M1.score, 'omitnan'), mean(M2.score, 'omitnan'), mean(M3.score, 'omitnan')];
L(end + 1) = "| 방식 | 통과한 식물 높이 수 (전체 " + numel(hps) + ") | 통과 높이의 평균 점수 |";
L(end + 1) = "|---|---|---|";
nm = {'M1', 'M2', 'M3'};
for m = 1:3, L(end + 1) = a('| %s | %d | %.3f |', nm{m}, np(m), ms(m)); end %#ok<AGROW>
L(end + 1) = "";
L(end + 1) = "M3는 높이마다 계획을 고르므로 M2 계획을 후보로 포함합니다. 그래서 M3의 점수는 M2보다 낮아질 수 없습니다 (같은 점수 정규화 안에서). 차이가 없으면 M3 선택이 소용없다는 뜻입니다.";
L(end + 1) = "";
L(end + 1) = "## 2. M3 일정 (`m3_schedule.csv`)";
L(end + 1) = "";
L(end + 1) = "| 식물 cm | H cm | 방식 | dx | N | 축소 | 판정 | 이유 |";
L(end + 1) = "|---|---|---|---|---|---|---|---|";
for i = 1:height(M3)
    r = M3(i, :);
    L(end + 1) = a('| %g | %g | %d | %g | %d | %g | %s | %s |', r.plant_cm, r.H_cm, r.mode, r.dx_cm, r.N, r.scale, yn{r.pass + 1}, r.why); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = "## 3. 프레임을 올리지 않는 경우 (렌즈 높이 고정)";
L(end + 1) = "";
L(end + 1) = "렌즈 높이는 식물 15 cm 에서 각 방식이 고른 값입니다 (M1 " + a('%g', F1.lens_cm(end)) + " cm, M2 " + a('%g', F2.lens_cm(end)) + " cm, M3 " + a('%g', F3.lens_cm(end)) + " cm). 재보정 규칙상 프레임을 올리는 횟수는 0 입니다.";
L(end + 1) = "";
L(end + 1) = "| 식물 cm | 방식 | H cm | 스테레오 커버 % | σz cm | 세션 s | 판정 |";
L(end + 1) = "|---|---|---|---|---|---|---|";
for hp = hps
    rr = {F1(F1.plant_cm == hp, :), F2(F2.plant_cm == hp, :), F3(F3.plant_cm == hp, :)};
    for m = 1:3
        r = rr{m};
        why = ""; if ~r.pass, why = " — " + r.fail; end
        L(end + 1) = a('| %g | %s | %g | %.0f | %.2f | %.1f | %s%s |', hp, nm{m}, r.H_cm, 100 * r.stereo_cov_top, r.sigma_z_pass_cm, r.session_s, yn{r.pass + 1}, why); %#ok<AGROW>
    end
end
L(end + 1) = "";
L(end + 1) = "## 4. 보정 (`calib_steps.csv`, `calib_effort.csv`)";
L(end + 1) = "";
L(end + 1) = "homefarm.A `docs/calibration.md` 의 단계 기준. 1 = 필요, 0.5 = 줄인 형태 또는 선택 점검, 0 = 필요 없음.";
L(end + 1) = "";
L(end + 1) = "| 단계 | M1 | M2 | M3 |";
L(end + 1) = "|---|---|---|---|";
for i = 1:height(steps)
    L(end + 1) = a('| %s | %g | %g | %g |', steps.step(i), steps.M1(i), steps.M2(i), steps.M3(i)); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = a('한 사이클 = 식물 높이 %s cm, 프레임을 %d번 올림. 사람 동작 = 보드를 한 번 옮기거나 놓는 일.', mat2str(hps), numel(hps) - 1);
L(end + 1) = "";
L(end + 1) = "| 방식 | 처음 이미지 | 처음 사람 동작 | 재보정 횟수/사이클 (규칙 + 충격 기대값) | 사이클 전체 이미지 | 사이클 전체 사람 동작 | 프레임 고정 시 전체 동작 |";
L(end + 1) = "|---|---|---|---|---|---|---|";
for m = 1:3
    L(end + 1) = a('| %s | %d | %d | %.1f (%.0f + %.1f) | %.0f | %.0f | %.0f |', Cal.mode(m), Cal.init_images(m), Cal.init_actions(m), ...
        Cal.recal_events(m), Cal.recal_rule_events(m), Cal.recal_knock_events(m), Cal.cycle_images(m), Cal.cycle_actions(m), Cal0.cycle_actions(m)); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = "재보정 규칙: 프레임 높이가 바뀌면 짧은 레일 점검 (레일이 있는 M2/M3 만). 카메라 충격·재초점은 내부 파라미터 + 스테레오 (+ 레일) 다시. M1은 문서에 프레임 상승 규칙이 없어서, 사진마다 구하는 마커 자세가 흡수한다고 가정했습니다 (오너 확인 필요).";
L(end + 1) = "";
L(end + 1) = "## 5. 민감도 (`sensitivity.csv`)";
L(end + 1) = "";
L(end + 1) = "| 경우 | 방식 | 통과하는 식물 높이 수 | 막는 규칙 (실패한 높이) |";
L(end + 1) = "|---|---|---|---|";
cs = unique(Sens.case_name, 'stable');
for i = 1:numel(cs)
    for m = 1:3
        q = Sens(Sens.case_name == cs(i) & Sens.mode == m, :);
        bad = q.main_failing_rule(q.n_pass == 0 & q.main_failing_rule ~= "");
        L(end + 1) = a('| %s | %s | %d / %d | %s |', cs(i), nm{m}, sum(q.n_pass > 0), height(q), strjoin(unique(bad)', ', ')); %#ok<AGROW>
    end
end
L(end + 1) = "";
L(end + 1) = "## 6. 가정과 주의";
L(end + 1) = "";
L(end + 1) = a('- 정지 위치 오차 sd 는 `hfb_params.json` 값 %g mm 입니다 (프롬프트의 3.5 mm 는 민감도 경우로 돌렸습니다).', P.geo.pos_err_sd_mm);
L(end + 1) = "- 1280 × 800 은 `hfb_params` 에 없어서 돌리지 않았습니다.";
L(end + 1) = "- 마커 줄 위치(y 1.5/28.5 cm, x 시작 2.5 cm)는 homefarm.A 에 값이 없어 둔 가정입니다 (`to_measure`).";
L(end + 1) = "- 솔기 해상도 단차는 핀홀 모델에서 0 입니다 (같은 깊이에서 화소 크기가 같고 계획마다 축소배율이 하나). 실제 렌즈 차이는 반영하지 못했습니다.";
L(end + 1) = "- 보정 이미지 수와 동작 수는 `calib.*` 파라미터로 계산한 가정값입니다.";
L(end + 1) = "- 세션 시간(M2/M3)은 기존 1자유도 Simulink 모델의 값입니다. M1은 촬영 시간만입니다 (움직임 없음).";
fid = fopen(path, 'w', 'n', 'UTF-8'); fprintf(fid, '%s\n', L); fclose(fid);
end

function s = best_of(rr, nm)
sc = cellfun(@(r) r.score, rr);
if all(isnan(sc))
    s = '세 방식 모두 통과하지 못함';
else
    [mx, k] = max(sc);
    ties = nm(abs(sc - mx) < 1e-9);
    s = strjoin(ties, ' = ');
    if numel(ties) == 0, s = nm{k}; end
end
end
