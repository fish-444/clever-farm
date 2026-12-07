function out_dir = hfb_light_report()
%HFB_LIGHT_REPORT Floor irradiance heatmaps of the empty bed vs LED 1/3 tilt (unvalidated model).
%   Writes results/light_<timestamp>/:
%     heatmaps_tilt.png        one heatmap per tilt in P.light.tilts_deg at P.light.lens_above_rail_cm,
%                              common colour scale, value = E / mean E at tilt 0
%     heatmaps_height.png      tilt 0 and grade-rule tilt at each lens height in the range
%     uniformity_vs_tilt.png   mean, min/mean, CV and zone means vs tilt for each lens height
%     light_stats.csv          the same numbers
%     light_maps.csv           long format: tilt_deg, x_cm, y_cm, E, E_rel (nominal height)
%   Model and assumptions: hfb_light_map.m. Bars: y = 0 (1), 15 (2), 30 (3); 1 and 3 tilt inward.
here = fileparts(mfilename('fullpath'));
addpath(here);
[P, ~, Gd] = hfb_params();
out_dir = fullfile(here, 'results', ['light_' datestr(now, 'yyyymmdd_HHMMSS')]); %#ok<TNOW1,DATST>
mkdir(out_dir);
set(0, 'DefaultFigureVisible', 'off');
tilts = P.light.tilts_deg;
H0 = P.light.lens_above_rail_cm;
heights = Gd.light.lens_above_rail_cm;
ref = hfb_light_map(P, 0, H0);
Eref = ref.stats.mean;

% ---------------- heatmaps per tilt (nominal height) ----------------
maps = cell(size(tilts));
for i = 1:numel(tilts), maps{i} = hfb_light_map(P, tilts(i), H0); end
cmax = max(cellfun(@(L) max(L.E(:)), maps)) / Eref;
f = figure('Position', [0 0 1500 330 * ceil(numel(tilts) / 4)], 'Color', 'w');
tl = tiledlayout(f, ceil(numel(tilts) / 4), 4, 'TileSpacing', 'compact', 'Padding', 'compact');
for i = 1:numel(tilts)
    heat(nexttile(tl), maps{i}, Eref, cmax, P);
    title(sprintf('tilt %g°  mean %.2f  min/mean %.2f', tilts(i), maps{i}.stats.mean / Eref, ...
        maps{i}.stats.min_over_mean));
end
cb = colorbar; cb.Layout.Tile = 'east'; cb.Label.String = 'E / mean E at tilt 0';
title(tl, sprintf(['Floor irradiance, empty bed (pot rail z 0), lens %g cm, LED bars %g cm above rail, ' ...
    'beam cos^{%g} — simulation, unvalidated'], H0, ref.z_bar_cm, P.light.beam_m));
exportgraphics(f, fullfile(out_dir, 'heatmaps_tilt.png'), 'Resolution', 130); close(f);

% ---------------- heatmaps per height: tilt 0 vs grade-rule tilt ----------------
f = figure('Position', [0 0 1500 260 * numel(heights) / 2], 'Color', 'w');
tl = tiledlayout(f, ceil(numel(heights) / 2), 4, 'TileSpacing', 'compact', 'Padding', 'compact');
for H = heights
    Lh0 = hfb_light_map(P, 0, H);
    tg = hfb_grade_tilt(H - P.geo.h_bar_cm, P.led); if tg < 0, tg = 0; end
    Lg = hfb_light_map(P, tg, H);
    e0 = Lh0.stats.mean;
    heat(nexttile(tl), Lh0, e0, 1.6, P);
    title(sprintf('lens %g cm, tilt 0°  min/mean %.2f', H, Lh0.stats.min_over_mean));
    heat(nexttile(tl), Lg, e0, 1.6, P);
    title(sprintf('lens %g cm, grade tilt %g°  min/mean %.2f', H, tg, Lg.stats.min_over_mean));
end
cb = colorbar; cb.Layout.Tile = 'east'; cb.Label.String = 'E / mean E at tilt 0 (same height)';
title(tl, 'Tilt 0 vs homefarm.A grade-rule tilt, each lens height (colour scale per height)');
exportgraphics(f, fullfile(out_dir, 'heatmaps_height.png'), 'Resolution', 110); close(f);

% ---------------- stats table ----------------
tt = 0:2.5:P.led.tilt_max_deg;
rows = {};
for H = heights
    e0 = hfb_light_map(P, 0, H).stats.mean;
    for t = tt
        s = hfb_light_map(P, t, H).stats;
        rows(end + 1, :) = {H, H - P.geo.h_bar_cm, t, s.mean, s.mean / e0, s.min_over_mean, ...
            s.min_over_max, s.cv, s.zone_mean(1) / s.mean, s.zone_mean(2) / s.mean, s.zone_mean(3) / s.mean}; %#ok<AGROW>
    end
end
S = cell2table(rows, 'VariableNames', {'lens_above_rail_cm', 'bar_above_rail_cm', 'tilt13_deg', ...
    'E_mean', 'E_mean_rel_tilt0', 'min_over_mean', 'min_over_max', 'cv', ...
    'front_zone_rel', 'centre_zone_rel', 'back_zone_rel'});
writetable(S, fullfile(out_dir, 'light_stats.csv'));

f = figure('Position', [0 0 1200 800], 'Color', 'w');
tl = tiledlayout(f, 2, 2, 'TileSpacing', 'compact');
items = {'E_mean_rel_tilt0', 'mean E / mean E at tilt 0'; 'min_over_mean', 'uniformity min/mean'; ...
    'cv', 'CV (std/mean)'; 'centre_zone_rel', 'centre zone (y 10-20) mean / bed mean'};
for k = 1:4
    nexttile(tl); hold on
    for H = heights
        r = S(S.lens_above_rail_cm == H, :);
        plot(r.tilt13_deg, r.(items{k, 1}), '-', 'DisplayName', sprintf('lens %g cm', H));
    end
    xlabel('LED 1/3 tilt (deg)'); ylabel(items{k, 2}); grid on;
    if k == 1, legend('Location', 'best'); end
end
title(tl, sprintf('Empty-bed floor light vs tilt (beam cos^{%g}, h_{bar} %g cm) — simulation, unvalidated', ...
    P.light.beam_m, P.geo.h_bar_cm));
exportgraphics(f, fullfile(out_dir, 'uniformity_vs_tilt.png'), 'Resolution', 120); close(f);

% ---------------- maps in long format ----------------
[Xg, Yg] = meshgrid(maps{1}.x, maps{1}.y);
M = [];
for i = 1:numel(tilts)
    M = [M; repmat(tilts(i), numel(Xg), 1), Xg(:), Yg(:), maps{i}.E(:), maps{i}.E(:) / Eref]; %#ok<AGROW>
end
writetable(array2table(M, 'VariableNames', {'tilt13_deg', 'x_cm', 'y_cm', 'E', 'E_rel_tilt0'}), ...
    fullfile(out_dir, 'light_maps.csv'));
fprintf('units: %s\nresults: %s\n', ref.units, out_dir);
end

function heat(ax, L, Eref, cmax, P)
imagesc(ax, L.x, L.y, L.E / Eref); axis(ax, 'xy', 'equal', 'tight');
clim(ax, [0 cmax]); colormap(ax, turbo);
hold(ax, 'on');
contour(ax, L.x, L.y, L.E / Eref, 6, 'k', 'LineWidth', 0.4);
for k = 1:3
    yb = P.geo.bar_y_cm(k);
    plot(ax, [P.light.bar_x0_cm, P.light.bar_x0_cm + P.light.bar_len_cm], [yb yb], 'w-', 'LineWidth', 3);
end
xlabel(ax, 'x (cm, rail)'); ylabel(ax, 'y (cm)');
end
