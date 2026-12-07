function hfb_view3d(run_dir, show, opts)
%HFB_VIEW3D 3D view of the homefarm B rig for the best candidate of a search run.
%   hfb_view3d()                 latest results/<run_id>, writes figures/rig_3d.png and rig_3d.gif
%   hfb_view3d(run_dir, true)    also leaves a rotatable figure open
%   hfb_view3d(run_dir, false, opts)  capture-mode views (2026-11-27): opts.long_side_along_x, opts.h_plant
%                                (cm), opts.plan_x (carriage x list, e.g. the fixed M1 position), opts.tag (title)
%   Plain MATLAB graphics (Simscape Multibody is not installed). Draws: bed tray, water level,
%   5 pot rails, example plants at the plant-top height, frame posts, LED bars 1-3 (1 and 3
%   tilted by the grade rule), rail, carriage, cam01/cam02, view frusta to the plant-top plane
%   and the footprints of every planned shot. The GIF moves the carriage along x(t) from
%   best_run_signals.csv (Simulink log). Illustration only: pot and plant layout is not measured.
here = fileparts(mfilename('fullpath'));
if nargin < 1 || isempty(run_dir)
    d = dir(fullfile(here, 'results', '*'));
    d = d([d.isdir] & ~startsWith({d.name}, '.'));
    [~, k] = max([d.datenum]);
    run_dir = fullfile(d(k).folder, d(k).name);
end
if nargin < 2, show = false; end
if nargin < 3, opts = struct(); end
P = hfb_params();
if isfield(opts, 'long_side_along_x'), P.geo.long_side_along_x = opts.long_side_along_x; end
C = readtable(fullfile(run_dir, 'candidates.csv'), 'TextType', 'string');
b = C(C.pass == 1, :);
if isempty(b), error('hfb_view3d:nobest', 'no passing candidate in %s', run_dir); end
b = b(1, :);
Sg = readtable(fullfile(run_dir, 'best_run_signals.csv'));
h_plant = P.scene.h_plant_cm;
if isfield(opts, 'h_plant'), h_plant = opts.h_plant; end
tag = '';
if isfield(opts, 'tag'), tag = [opts.tag ' - ']; end
[plan_x, plan_n] = hfb_plan(b.dx_cm, b.shots, P);
plan_x = plan_x(1:plan_n);
if isfield(opts, 'plan_x'), plan_x = opts.plan_x; end
tilt = b.tilt13_deg;
g = hfb_geometry(b.s_y_cm, b.dx_cm, b.H_cm, h_plant, tilt, b.shots, P.geo);

fig_dir = fullfile(run_dir, 'figures');
if ~isfolder(fig_dir), mkdir(fig_dir); end
if ~show, set(0, 'DefaultFigureVisible', 'off'); end
f = figure('Position', [0 0 1100 800], 'Color', 'w');
ax = axes(f); hold(ax, 'on'); axis(ax, 'equal'); grid(ax, 'on'); view(ax, -35, 22);
xlabel(ax, 'x (cm, rail)'); ylabel(ax, 'y (cm)'); zlabel(ax, 'z (cm, pot rail = 0)');
lighting(ax, 'gouraud'); camlight(ax, 'headlight');
title(ax, sprintf(['%sHomefarm B mockup (simulation) — s_y %g, dx %g, H %g cm, %g shots, LED 1/3 tilt %g°\n' ...
    'z: lens %.1f, LED bars %.1f, plant top %.1f cm'], tag, b.s_y_cm, b.dx_cm, b.H_cm, b.shots, tilt, ...
    g.Z_top + h_plant, g.Z_top + h_plant - P.geo.h_bar_cm, h_plant));
static_scene(ax, P, g, h_plant, tilt, plan_x, b);
dyn = draw_carriage(ax, [], P, g, h_plant, b, plan_x(1), false);
zl = g.Z_top + h_plant;
axis(ax, [-5 P.geo.bed_x_cm + 5, -8 P.geo.bed_y_cm + 8, -14 zl + 8]);
exportgraphics(f, fullfile(fig_dir, 'rig_3d.png'), 'Resolution', 150);

% animation along the simulated carriage position
t = Sg.t_s; x = Sg.x; cap = Sg.capturing;
ts = 0:0.5:t(end);
gif = fullfile(fig_dir, 'rig_3d.gif');
for i = 1:numel(ts)
    k = find(t <= ts(i), 1, 'last');
    dyn = draw_carriage(ax, dyn, P, g, h_plant, b, x(k), cap(k) > 0.5);
    subtitle(ax, sprintf('t = %5.1f s   x = %5.1f cm   %s', ts(i), x(k), ternary(cap(k) > 0.5, 'CAPTURE', '')));
    drawnow;
    im = print(f, '-RGBImage', '-r60');
    [A, map] = rgb2ind(im, 128);
    if i == 1
        imwrite(A, map, gif, 'gif', 'LoopCount', inf, 'DelayTime', 0.1);
    else
        imwrite(A, map, gif, 'gif', 'WriteMode', 'append', 'DelayTime', 0.1);
    end
end
fprintf('wrote %s and %s\n', fullfile(fig_dir, 'rig_3d.png'), gif);
if ~show, close(f); set(0, 'DefaultFigureVisible', 'on'); end
end

% ============================================================================================
function static_scene(ax, P, g, h, tilt, plan_x, b)
bx = P.geo.bed_x_cm; by = P.geo.bed_y_cm;
zl = g.Z_top + h;                                   % lens above pot rail
zb = zl - P.geo.h_bar_cm;                           % LED bar centre
% tray and water
box(ax, [0 bx], [0 by], [-12 0], [0.85 0.85 0.85], 0.15);
wz = -P.water.level_below_rail_cm;
patch(ax, [0 bx bx 0], [0 0 by by], wz * [1 1 1 1], [0.3 0.55 0.95], 'FaceAlpha', 0.35, 'EdgeColor', 'none');
% water sensor on a pot rail
box(ax, [bx - 4 bx - 1], [1 4], [0 1.5], [0.2 0.2 0.2], 1);
plot3(ax, [bx - 2.5 bx - 2.5], [2.5 2.5], [0 wz], ':', 'Color', [0.1 0.3 0.8], 'LineWidth', 1.5);
% pot rails (illustrative spacing) and plants
ry = linspace(3, by - 3, 5);
for y = ry
    box(ax, [0 bx], y + [-0.6 0.6], [-0.6 0], [0.6 0.45 0.3], 1);
end
for y = ry(2:2:end)
    for xp = 8:11:bx - 4
        plant(ax, xp, y, h);
    end
end
patch(ax, [0 bx bx 0], [0 0 by by], h * [1 1 1 1], [0.3 0.75 0.3], 'FaceAlpha', 0.08, 'EdgeColor', [0.3 0.6 0.3], 'LineStyle', '--');
% frame posts and upper frame
for cx = [0 bx]
    for cy = [0 by]
        plot3(ax, [cx cx], [cy cy], [-12 zl + 4], '-', 'Color', [0.5 0.5 0.5], 'LineWidth', 3);
    end
end
plot3(ax, [0 bx bx 0 0], [0 0 by by 0], (zl + 4) * ones(1, 5), '-', 'Color', [0.5 0.5 0.5], 'LineWidth', 3);
% LED bars 1..3
tilts = [tilt 0 -tilt];
for k = 1:3
    bar3d(ax, P.geo.bar_y_cm(k), zb, P.geo.bar_width_cm, P.geo.bar_thickness_cm, tilts(k), bx);
end
% rail above the LED bars along bar 2
box(ax, [0 bx], P.geo.bar_y_cm(2) + [-1 1], zl + [2.5 3.5], [0.35 0.35 0.4], 1);
% footprints of every shot at the plant top (outline), stereo overlap shaded
yc = P.geo.bar_y_cm(2) + [-b.s_y_cm b.s_y_cm] / 2;
cols = [0.95 0.55 0.1; 0.15 0.45 0.9];
for xs = plan_x
    for c = 1:2
        fx = xs + [-1 1 1 -1 -1] * g.wx_top / 2; fy = yc(c) + [-1 -1 1 1 -1] * g.wy_top / 2;
        plot3(ax, fx, fy, (h + 0.05) * ones(1, 5), '-', 'Color', [cols(c, :) 0.6], 'LineWidth', 1);
    end
end
end

function dyn = draw_carriage(ax, dyn, P, g, h, b, x, capturing)
if ~isempty(dyn), delete(dyn); end
dyn = gobjects(0);
zl = g.Z_top + h;
yc = P.geo.bar_y_cm(2) + [-b.s_y_cm b.s_y_cm] / 2;
w = P.motion.carriage_w_x_cm;
dyn(end + 1) = box(ax, x + [-w w] / 2, [yc(1) - 1.5, yc(2) + 1.5], zl + [1 2.5], [0.25 0.25 0.3], 1);
cols = [0.95 0.55 0.1; 0.15 0.45 0.9];
for c = 1:2
    dyn(end + 1) = box(ax, x + [-1 1], yc(c) + [-1 1], zl + [0 1], cols(c, :), 1); %#ok<AGROW>
    fx = x + [-1 1 1 -1] * g.wx_top / 2; fy = yc(c) + [-1 -1 1 1] * g.wy_top / 2;
    a = 0.12; if capturing, a = 0.35; end
    dyn(end + 1) = patch(ax, fx, fy, (h + 0.1) * ones(1, 4), cols(c, :), 'FaceAlpha', a, 'EdgeColor', cols(c, :), 'LineWidth', 1.5); %#ok<AGROW>
    for k = 1:4
        dyn(end + 1) = plot3(ax, [x fx(k)], [yc(c) fy(k)], [zl h], '-', 'Color', [cols(c, :) 0.5]); %#ok<AGROW>
    end
end
end

function hdl = box(ax, xr, yr, zr, col, alpha)
[X, Y, Z] = ndgrid(xr, yr, zr);
V = [X(:) Y(:) Z(:)];
F = [1 2 4 3; 5 6 8 7; 1 2 6 5; 3 4 8 7; 1 3 7 5; 2 4 8 6];
hdl = patch(ax, 'Vertices', V, 'Faces', F, 'FaceColor', col, 'FaceAlpha', alpha, 'EdgeColor', col * 0.6);
end

function bar3d(ax, y0, z0, wdt, th, tilt, len)
% LED bar along x, cross-section rotated by tilt (positive: face toward +y), lit face drawn yellow
u = [cosd(tilt) sind(tilt)]; v = [-sind(tilt) cosd(tilt)];
cs = [y0 z0] + [-1 -1; 1 -1; 1 1; -1 1] .* [wdt th] / 2 * [u; v];
V = [zeros(4, 1) cs; len * ones(4, 1) cs];
F = [1 2 6 5; 2 3 7 6; 3 4 8 7; 4 1 5 8; 1 2 3 4; 5 6 7 8];
patch(ax, 'Vertices', V, 'Faces', F, 'FaceColor', [0.92 0.92 0.92], 'EdgeColor', [0.4 0.4 0.4]);
patch(ax, 'Vertices', V, 'Faces', [1 2 6 5], 'FaceColor', [1 0.9 0.3], 'EdgeColor', 'none');  % emitting face (down)
end

function plant(ax, x, y, h)
[X, Y, Z] = cylinder([1.5 1.2], 12);
surf(ax, X + x, Y + y, Z * 2 - 2, 'FaceColor', [0.55 0.35 0.2], 'EdgeColor', 'none');   % pot below rail
[X, Y, Z] = sphere(12);
r = max(h / 3, 1);
surf(ax, X * r * 1.3 + x, Y * r * 1.3 + y, Z * r + (h - r), 'FaceColor', [0.25 0.65 0.25], 'EdgeColor', 'none', 'FaceAlpha', 0.9);
plot3(ax, [x x], [y y], [0 h - r], '-', 'Color', [0.2 0.5 0.2], 'LineWidth', 2);
end

function s = ternary(c, a, b)
if c, s = a; else, s = b; end
end
