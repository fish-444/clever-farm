function run_spacing_search(preset)
%RUN_SPACING_SEARCH Grid search of lane spacing s_y, shot spacing dx, frame height H and shots.
%   run_spacing_search()               preset 'top_height'
%   run_spacing_search('leaf_detail')
%   Geometry: hfb_geometry over the whole grid (worst case over plant heights).
%   Timing and interlock: homefarm_b_mockup simulated once per distinct (dx, shots, LED tilt);
%   no Design Optimization / Parallel toolbox on this PC -> serial sim over a grid.
%   Output: results/<run_id>/ candidates.csv, timing.csv, sensitivity.csv, best_run_signals.csv,
%   best.md (Korean), meta.json, figures/*.png. Best = best within the searched ranges only.
if nargin < 1, preset = 'top_height'; end
here = fileparts(mfilename('fullpath'));
addpath(here);
[P, ~, Gd] = hfb_params();
W = purpose_presets(preset);                 % declared before the run
rng(P.search.seed, 'twister');
run_id = sprintf('%s_%s', datestr(now, 'yyyymmdd_HHMMSS'), preset); %#ok<TNOW1,DATST>
out_dir = fullfile(here, 'results', run_id);
fig_dir = fullfile(out_dir, 'figures');
mkdir(fig_dir);
cache = containers.Map();

% ---------------- nominal search ----------------
[C, cache] = evaluate_grid(P, W, cache, Gd);
writetable(C, fullfile(out_dir, 'candidates.csv'));
best = pick_best(C);
fprintf('nominal: %d candidates, %d pass\n', height(C), sum(C.pass));

% ---------------- sensitivity ----------------
cases = {'nominal', P};
add = @(cs, name, Q) [cs; {name, Q}];
Q = P; Q.geo.fov_scale = 0.9; cases = add(cases, 'FOV -10 %', Q);
Q = P; Q.geo.fov_scale = 1.1; cases = add(cases, 'FOV +10 %', Q);
Q = P; Q.geo.fov_preset = 2; cases = add(cases, 'FOV manual 60x47', Q);
Q = P; Q.geo.sag_mm = 3; cases = add(cases, 'sag 3 mm', Q);
for hb = [0 5 10]
    Q = P; Q.geo.h_bar_cm = hb; cases = add(cases, sprintf('h_bar %d cm', hb), Q);
end
Q = P; Q.geo.bar_width_cm = 4; cases = add(cases, 'bar width 4 cm', Q);
S = table();
for i = 1:size(cases, 1)
    if i == 1
        Ci = C;
    else
        [Ci, cache] = evaluate_grid(cases{i, 2}, W, cache, Gd);
    end
    bi = pick_best(Ci);
    nominal_best_row = Ci(Ci.s_y_cm == best.s_y_cm & Ci.dx_cm == best.dx_cm & Ci.H_cm == best.H_cm & ...
        Ci.shots == best.shots, :);
    row = table(string(cases{i, 1}), sum(Ci.pass), NaN, NaN, NaN, NaN, NaN, NaN, false, ...
        nominal_best_row.pass, string(nominal_best_row.reason), ...
        'VariableNames', {'case', 'n_pass', 's_y_cm', 'dx_cm', 'H_cm', 'shots', 'sigma_z_top', ...
        'session_s', 'best_changed', 'nominal_best_still_passes', 'nominal_best_reason'});
    if ~isempty(bi)
        row.s_y_cm = bi.s_y_cm; row.dx_cm = bi.dx_cm; row.H_cm = bi.H_cm; row.shots = bi.shots;
        row.sigma_z_top = bi.sigma_z_top; row.session_s = bi.session_s;
        row.best_changed = isempty(best) || any([bi.s_y_cm bi.dx_cm bi.H_cm bi.shots] ~= ...
            [best.s_y_cm best.dx_cm best.H_cm best.shots]);
    end
    S = [S; row]; %#ok<AGROW>
end
writetable(S, fullfile(out_dir, 'sensitivity.csv'));

% ---------------- timing table, best run log ----------------
T = timing_table(cache);
writetable(T, fullfile(out_dir, 'timing.csv'));
if ~isempty(best)
    R = hfb_run_struct(P, best.s_y_cm, best.dx_cm, best.H_cm, best.shots);
    [~, out] = hfb_run_once(P, R);
    export_log(out.logsout, fullfile(out_dir, 'best_run_signals.csv'));
end

% ---------------- figures ----------------
make_figures(C, best, P, fig_dir);

% ---------------- meta and report ----------------
meta = struct('run_id', run_id, 'preset', W, 'seed', int64(P.search.seed), 'matlab', version, ...
    'params_sha256', file_hash(fullfile(here, 'hfb_params.json')), ...
    'toolboxes', 'mockup uses plain Simulink (1-DOF carriage, MATLAB Function state machines, serial grid); Simscape Multibody only for the 3D viewer', ...
    'n_candidates', height(C), 'n_pass', sum(C.pass), 'n_sims', double(cache.Count));
fid = fopen(fullfile(out_dir, 'meta.json'), 'w'); fwrite(fid, jsonencode(meta, 'PrettyPrint', true)); fclose(fid);
write_best_md(fullfile(out_dir, 'best.md'), C, best, S, T, P, W, run_id);
fprintf('results: %s\n', out_dir);
end

% ============================================================================================
function [C, cache] = evaluate_grid(P, W, cache, Gd)
sy = Gd.search.s_y_cm; dxs = Gd.search.dx_cm;
Hs = Gd.search.H_cm; Ns = Gd.search.shots;
hp = P.search.plant_heights_cm;
[SY, DX, HH, NN] = ndgrid(sy, dxs, Hs, Ns);
n = numel(SY);
names = {'s_y_cm', 'dx_cm', 'H_cm', 'shots', 'tilt13_deg', 'fx', 'wx_top', 'wy_top', 'overlap_top', ...
    'overlap_rail_min', 'disp_top_px', 'scale', 'disp_top_scaled_px', 'sigma_z_top', 'sigma_z_rail_max', ...
    'cross_disp_px', 'cross_overlap', 'cross_sigma_z', 'bar_frac_cam01', 'bar_frac_cam02', 'bar_frac_max', ...
    'uncovered_top_cm', 'uncovered_rail_max_cm', 'y_margin_top_cm', 'x_stereo_cov', 'x_mono_cov', ...
    'plan_fits', 'session_s', 'resid_max_mm', 'violations', 'overlap_top_min', 'disp_pos_sd_px', ...
    'sigma_z_top_timed'};
M = nan(n, numel(names));
reason = strings(n, 1);
for i = 1:n
    % homefarm.A interlock (owner 2026-11-22): the bridge moves only with the bars at home (or
    % at the safe angle), so every capture of a session sees the bars there, not at the grade tilt.
    tilt = P.led.tilt_home_deg;
    if P.led.safe_while_moving_deg >= -360, tilt = P.led.safe_while_moving_deg; end
    ov_r = inf; sz_r = -inf; unc_r = -inf;
    for j = 1:numel(hp)
        g = hfb_geometry(SY(i), DX(i), HH(i), hp(j), tilt, NN(i), P.geo);
        ov_r = min(ov_r, g.overlap_rail); sz_r = max(sz_r, g.sigma_z_rail); unc_r = max(unc_r, g.uncovered_rail_cm);
    end
    [~, ~, ~, fits, why_fit] = hfb_plan(DX(i), NN(i), P);
    sess = NaN; resid = NaN; viol = NaN;
    if fits
        [tm, cache] = timing(P, SY(i), DX(i), HH(i), NN(i), tilt, cache);
        sess = tm.session_s; resid = tm.resid_max_mm; viol = tm.violations;
    end
    M(i, :) = [SY(i), DX(i), HH(i), NN(i), tilt, g.fx, g.wx_top, g.wy_top, g.overlap_top, ov_r, ...
        g.disp_top_px, g.scale, g.disp_top_scaled_px, g.sigma_z_top, sz_r, g.cross_disp_px, ...
        g.cross_overlap, g.cross_sigma_z, g.bar_frac(1), g.bar_frac(2), g.bar_frac_max, ...
        g.uncovered_top_cm, unc_r, g.y_margin_top_cm, g.x_stereo_cov, g.x_mono_cov, fits, sess, resid, viol, ...
        g.overlap_top_min, g.disp_pos_sd_px, g.sigma_z_top_timed];
    r = strings(0);
    if ~fits, r(end + 1) = why_fit; end %#ok<AGROW>
    if g.scale == 0, r(end + 1) = sprintf('disparity %.0f px > D_max at every downscale', g.disp_top_px); end %#ok<AGROW>
    if g.bar_frac_max > P.geo.bar_view_frac_max
        r(end + 1) = sprintf('LED bar blocks %.0f %% of image', 100 * g.bar_frac_max); %#ok<AGROW>
    end
    if g.uncovered_top_cm > P.geo.cover_tol_cm
        r(end + 1) = sprintf('%.1f cm of bed width uncovered at plant top', g.uncovered_top_cm); %#ok<AGROW>
    end
    if g.overlap_top_min < P.geo.overlap_min      % timed-rail position error carried (dx + 2 sigma_dx)
        r(end + 1) = sprintf('along-rail overlap %.2f (worst with position error) < %.2f', g.overlap_top_min, P.geo.overlap_min); %#ok<AGROW>
    end
    if g.scale > 0 && (g.disp_top_px + 2 * g.disp_pos_sd_px) * g.scale > P.geo.num_disparities
        r(end + 1) = 'disparity + 2 sd (position error) above D_max at the chosen downscale'; %#ok<AGROW>
    end
    if fits && viol > 0, r(end + 1) = sprintf('%d interlock violations', viol); end %#ok<AGROW>
    if fits && resid > P.motion.settle_tol_mm, r(end + 1) = 'residual vibration above bound at capture'; end %#ok<AGROW>
    reason(i) = strjoin(r, '; ');
end
C = array2table(M, 'VariableNames', names);
C.pass = reason == "";
C.reason = reason;
C.score = nan(n, 1);
k = C.pass;
if any(k)
    nz = @(v) (v - min(v(k))) ./ max(max(v(k)) - min(v(k)), eps);
    cov = 0.5 * nz(C.y_margin_top_cm) + 0.5 * nz(C.x_stereo_cov);
    sc = W.sigma_z * (1 - nz(C.sigma_z_top)) + W.overlap * nz(C.overlap_top) + ...
        W.coverage * nz(cov) + W.time * (1 - nz(C.session_s));
    C.score(k) = sc(k);
end
C = sortrows(C, {'pass', 'score'}, {'descend', 'descend'});
end

function [tm, cache] = timing(P, s_y, dx, H, N, tilt, cache)
key = sprintf('%g_%g_%g_%s', dx, N, tilt, motion_key(P));
if isKey(cache, key)
    tm = cache(key); return
end
R = hfb_run_struct(P, s_y, dx, H, N);
res = hfb_run_once(P, R);
tm = struct('dx_cm', dx, 'shots', N, 'tilt13_deg', tilt, 'session_s', res.session_s, ...
    'resid_max_mm', res.resid_max_mm, 'violations', res.violations, 'n_captures', res.n_captures, ...
    'settle_mean_s', mean(res.settle_s));
cache(key) = tm;
end

function k = motion_key(P)
m = P.motion;
k = sprintf('%g_', m.rail_x_min_cm, m.rail_x_max_cm, m.carriage_w_x_cm, m.v_max_cm_s, m.a_max_cm_s2, ...
    m.f_n_hz, m.zeta, m.capture_s, m.cam_gap_s, P.led.tilt_rate_deg_s, m.mode, m.v_dc_cm_s, ...
    m.settle_fixed_s, P.geo.pos_err_sd_mm, m.pos_err_seed);
end

function T = timing_table(cache)
v = values(cache);
T = struct2table([v{:}]');
T = sortrows(T, {'shots', 'dx_cm', 'tilt13_deg'});
end

function b = pick_best(C)
b = C(C.pass, :);
if ~isempty(b), b = b(1, :); end
end

function export_log(L, path)
% All logged signals resampled on the sequencer time base, one column per signal element.
ref = L.get('capturing').Values.Time;
T = table(ref, 'VariableNames', {'t_s'});
for i = 1:L.numElements
    e = L.getElement(i); v = e.Values;
    d = double(squeeze(v.Data));
    if size(d, 1) ~= numel(v.Time), d = d'; end
    [tu, iu] = unique(v.Time);
    for c = 1:size(d, 2)
        nm = e.Name; if size(d, 2) > 1, nm = sprintf('%s_%d', nm, c); end
        T.(nm) = interp1(tu, d(iu, c), ref, 'previous', 'extrap');
    end
end
writetable(T, path);
end

function h = file_hash(path)
md = java.security.MessageDigest.getInstance('SHA-256');
md.update(uint8(unicode2native(fileread(path), 'UTF-8')));
h = lower(reshape(dec2hex(typecast(md.digest(), 'uint8'))', 1, []));
h = h(1:12);
end

function make_figures(C, best, P, fig_dir)
set(0, 'DefaultFigureVisible', 'off');
Hs = unique(C.H_cm); dxs = unique(C.dx_cm);
Hb = 40; if ~isempty(best), Hb = best.H_cm; end
% 1. sigma_z vs dx per H (independent of s_y and shots)
f = figure('Position', [0 0 800 500]); hold on
for H = Hs'
    r = C(C.H_cm == H & C.s_y_cm == min(C.s_y_cm) & C.shots == min(C.shots), :);
    r = sortrows(r, 'dx_cm');
    plot(r.dx_cm, r.sigma_z_top, '-o', 'DisplayName', sprintf('H %d cm', H));
end
xlabel('shot spacing dx (cm)'); ylabel('\sigma_z at plant top (cm)'); grid on; legend('Location', 'best');
title('Depth uncertainty vs dx (gaps: disparity above D_{max} at every downscale)');
exportgraphics(f, fullfile(fig_dir, 'sigma_z_vs_dx.png')); close(f);
% 2. max disparity vs dx with D_max per downscale
f = figure('Position', [0 0 800 500]); hold on
fx = C.fx(1);
for H = Hs'
    plot(dxs, fx * dxs / (H - P.geo.sag_mm / 10), '-', 'DisplayName', sprintf('H %d cm', H));
end
for s = P.geo.downscales
    yline(P.geo.num_disparities / s, '--k', sprintf('D_{max} at downscale %g', s), 'HandleVisibility', 'off');
end
xlabel('shot spacing dx (cm)'); ylabel('disparity at plant top, full resolution (px)'); grid on;
legend('Location', 'northwest'); title('Max disparity vs dx (nominal FOV)');
exportgraphics(f, fullfile(fig_dir, 'disparity_vs_dx.png')); close(f);
% 3. bar in view vs s_y for several h_bar
f = figure('Position', [0 0 800 500]); hold on
sy = unique(C.s_y_cm);
for hb = 0:2:10
    G = P.geo; G.h_bar_cm = hb;
    tilt = hfb_grade_tilt(Hb - hb, P.led); if tilt < 0, tilt = P.led.tilt_home_deg; end
    fr = arrayfun(@(s) hfb_geometry(s, 8, Hb, 10, tilt, 4, G).bar_frac_max, sy);
    plot(sy, 100 * fr, '-o', 'DisplayName', sprintf('h_{bar} %d cm', hb));
end
yline(100 * P.geo.bar_view_frac_max, '--r', 'limit', 'HandleVisibility', 'off');
xlabel('lane spacing s_y (cm)'); ylabel('image height blocked by LED bars (%)'); grid on;
legend('Location', 'best'); title(sprintf('LED bars in view vs s_y (H %d cm, bar width %g cm)', Hb, P.geo.bar_width_cm));
exportgraphics(f, fullfile(fig_dir, 'bar_in_view_vs_s_y.png')); close(f);
% 4. session time vs shots
f = figure('Position', [0 0 800 500]); hold on
for dx = dxs(1:2:end)'
    r = C(C.dx_cm == dx & C.s_y_cm == min(C.s_y_cm) & C.H_cm == Hb, :);
    r = sortrows(r, 'shots');
    plot(r.shots, r.session_s, '-o', 'DisplayName', sprintf('dx %d cm', dx));
end
xlabel('shots per session'); ylabel('session time (s)'); grid on; legend('Location', 'northwest');
title(sprintf('Session time (Simulink, v_{max} %g cm/s, a_{max} %g cm/s^2, return home)', ...
    P.motion.v_max_cm_s, P.motion.a_max_cm_s2));
exportgraphics(f, fullfile(fig_dir, 'session_time_vs_shots.png')); close(f);
end

function write_best_md(path, C, best, S, T, P, W, run_id)
[~, meta] = hfb_params();
L = strings(0);
a = @(varargin) string(sprintf(varargin{:}));
L(end + 1) = a('# 홈팜 B 카메라 간격 탐색 결과 — %s', run_id);
L(end + 1) = "";
L(end + 1) = "시뮬레이션 추정값이며 실측이 아닙니다. 아래 '최적'은 **탐색한 범위 안에서** 점수가 가장 높은 조합일 뿐, 전역 최적이 아닙니다.";
L(end + 1) = "";
L(end + 1) = "## 1. 결과";
L(end + 1) = "";
if isempty(best)
    L(end + 1) = "통과한 후보가 없습니다. 3절의 탈락 사유를 보세요.";
else
    L(end + 1) = "| 항목 | 값 |";
    L(end + 1) = "|---|---|";
    L(end + 1) = a('| 카메라 간격 s_y | %g cm |', best.s_y_cm);
    L(end + 1) = a('| 촬영 간격 dx | %g cm |', best.dx_cm);
    L(end + 1) = a('| 렌즈 높이 H (식물 상단 위) | %g cm |', best.H_cm);
    L(end + 1) = a('| 촬영 횟수 | %g 회 |', best.shots);
    L(end + 1) = a('| σz (식물 상단) | %.3f cm (σd %.1f px, 미검증) |', best.sigma_z_top, P.geo.sigma_d_px);
    L(end + 1) = a('| 시차 (원본 해상도) | %.0f px, 축소 %g배 사용 |', best.disp_top_px, best.scale);
    L(end + 1) = a('| 레일 방향 겹침 | %.0f %% |', 100 * best.overlap_top);
    L(end + 1) = a('| 베드 x 스테레오 커버 | %.0f %% |', 100 * best.x_stereo_cov);
    L(end + 1) = a('| y 여유 (식물 상단) | %.1f cm |', best.y_margin_top_cm);
    L(end + 1) = a('| LED 바 가림 (최대) | %.1f %% |', 100 * best.bar_frac_max);
    L(end + 1) = a('| LED ①③ 기울기 (등급 규칙) | %g° |', best.tilt13_deg);
    L(end + 1) = a('| 세션 시간 | %.1f s |', best.session_s);
    L(end + 1) = a('| 촬영 중 잔류진동 | %.3f mm |', best.resid_max_mm);
    L(end + 1) = a('| 인터록 위반 | %d |', best.violations);
    vars = {'s_y_cm', 's_y'; 'dx_cm', 'dx'; 'H_cm', 'H'; 'shots', '촬영 횟수'};
    for i = 1:size(vars, 1)
        v = C.(vars{i, 1});
        if best.(vars{i, 1}) == min(v) || best.(vars{i, 1}) == max(v)
            L(end + 1) = ""; %#ok<AGROW>
            L(end + 1) = a('**주의: %s = %g 는 탐색 범위(%g–%g)의 끝값입니다.** 범위를 넓히면 결과가 바뀔 수 있습니다.', ...
                vars{i, 2}, best.(vars{i, 1}), min(v), max(v)); %#ok<AGROW>
        end
    end
end
L(end + 1) = "";
L(end + 1) = a('후보 %d개 중 %d개 통과. 점수 가중치(`purpose_presets(''%s'')`, 미검증): σz %.2f, 겹침 %.2f, 커버 %.2f, 시간 %.2f.', ...
    height(C), sum(C.pass), W.name, W.sigma_z, W.overlap, W.coverage, W.time);
L(end + 1) = "";
L(end + 1) = "## 2. 상위 5개";
L(end + 1) = "";
L(end + 1) = "| s_y | dx | H | 횟수 | σz cm | 겹침 | x 커버 | 시간 s | 점수 |";
L(end + 1) = "|---|---|---|---|---|---|---|---|---|";
top = C(C.pass, :);
for i = 1:min(5, height(top))
    r = top(i, :);
    L(end + 1) = a('| %g | %g | %g | %g | %.3f | %.2f | %.2f | %.1f | %.3f |', r.s_y_cm, r.dx_cm, r.H_cm, ...
        r.shots, r.sigma_z_top, r.overlap_top, r.x_stereo_cov, r.session_s, r.score); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = "## 3. 탈락 사유 (후보 수, 한 후보가 여러 사유에 걸릴 수 있음)";
L(end + 1) = "";
keys = {'outside usable rail', 'disparity', 'LED bar', 'uncovered', 'overlap', 'interlock', 'residual'};
ko = {'레일 이동범위 밖', '시차가 D_max 초과 (모든 축소배율)', 'LED 바 가림 한도 초과', ...
      '식물 상단에서 베드 폭 미커버', '레일 방향 겹침 부족', '인터록 위반', '촬영 중 잔류진동 초과'};
L(end + 1) = "| 사유 | 후보 수 |";
L(end + 1) = "|---|---|";
for i = 1:numel(keys)
    L(end + 1) = a('| %s | %d |', ko{i}, sum(contains(C.reason, keys{i}))); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = "## 4. 민감도";
L(end + 1) = "";
L(end + 1) = "| 경우 | 통과 수 | 최적 (s_y, dx, H, 횟수) | σz cm | 최적 바뀜 | 공칭 최적이 여전히 통과 |";
L(end + 1) = "|---|---|---|---|---|---|";
yn = {'아니오', '예'};
for i = 1:height(S)
    r = S(i, :);
    note = "";
    if ~r.nominal_best_still_passes, note = " (" + r.nominal_best_reason + ")"; end
    L(end + 1) = a('| %s | %d | %g, %g, %g, %g | %.3f | %s | %s%s |', r.case, r.n_pass, r.s_y_cm, r.dx_cm, ...
        r.H_cm, r.shots, r.sigma_z_top, yn{r.best_changed + 1}, yn{r.nominal_best_still_passes + 1}, note); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = "## 5. 가정 (상태가 to_measure / assumed 인 값)";
L(end + 1) = "";
L(end + 1) = "| 그룹 | 이름 | 값 | 단위 | 상태 | 범위 |";
L(end + 1) = "|---|---|---|---|---|---|";
m = meta(ismember(meta.status, {'to_measure', 'assumed'}), :);
for i = 1:height(m)
    L(end + 1) = a('| %s | %s | %s | %s | %s | %s |', m.group{i}, m.name{i}, m.value{i}, m.unit{i}, ...
        m.status{i}, m.range{i}); %#ok<AGROW>
end
L(end + 1) = "";
L(end + 1) = "## 6. 주의";
L(end + 1) = "";
L(end + 1) = "- 기하 지표는 Python `tier1.py`가 기준입니다. 아직 없어서 교차검증 S3는 `pending` 입니다.";
L(end + 1) = "- FOV 두 값(대각 70° 핀홀 62.8×37.9°, 제작설명서 60×47°)이 서로 맞지 않습니다. 공칭은 대각 70°이고 60×47은 민감도 표에 있습니다.";
L(end + 1) = "- 세션 시간은 1자유도 캐리지 모델과 가정한 속도·가속도로 계산했습니다.";
L(end + 1) = "- 레일 처짐은 최악값(중앙)을 렌즈 높이에서 뺐습니다.";
L(end + 1) = a('- 타이밍 시뮬레이션 %d회 (dx, 횟수, LED 기울기 조합당 1회). 시드 %d 고정.', height(T), P.search.seed);
fid = fopen(path, 'w', 'n', 'UTF-8'); fprintf(fid, '%s\n', L); fclose(fid);
end

