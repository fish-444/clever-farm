function build_homefarm_b_3d(run_dir)
%BUILD_HOMEFARM_B_3D Simscape Multibody 3D playback of the best candidate of a search run.
%   build_homefarm_b_3d()          uses the latest results/<run_id>
%   Builds homefarm_b_3d.slx: bed tray, water level, pot rails, example plants, plant-top plane,
%   frame posts, LED bars 1-3 (1 and 3 on revolute joints), rail, carriage on a prismatic joint,
%   cam01/cam02 and their plant-top footprints. Joint motion is the Simulink log of
%   homefarm_b_mockup (x(t), LED tilt(t)) from best_run_signals.csv, so this model is a
%   kinematic viewer: dynamics stay in homefarm_b_mockup (1-DOF carriage). Open the model and
%   press Run to see it in Mechanics Explorer. Pot and plant layout is illustrative only.
%   Frame: x along the rail, y across, z up, pot rail z = 0, units cm and deg.
here = fileparts(mfilename('fullpath'));
addpath(here);
if nargin < 1 || isempty(run_dir), run_dir = latest_run(here); end
P = hfb_params();
C = readtable(fullfile(run_dir, 'candidates.csv'), 'TextType', 'string');
b = C(C.pass == 1, :);
if isempty(b), error('build_homefarm_b_3d:nobest', 'no passing candidate in %s', run_dir); end
b = b(1, :);
S = readtable(fullfile(run_dir, 'best_run_signals.csv'));
h = P.scene.h_plant_cm;
g = hfb_geometry(b.s_y_cm, b.dx_cm, b.H_cm, h, b.tilt13_deg, b.shots, P.geo);
zl = g.Z_top + h;                       % lens above pot rail
zb = zl - P.geo.h_bar_cm;               % LED bar centre
[tu, iu] = unique(S.t_s);
x_ts = timeseries(S.x(iu), tu, 'Name', 'x_cm');
tilt_ts = timeseries(S.tilt_1(iu), tu, 'Name', 'tilt13_deg');

mdl = 'homefarm_b_3d';
if bdIsLoaded(mdl), close_system(mdl, 0); end
new_system(mdl);
load_system('sm_lib'); load_system('nesl_utility');
set_param(mdl, 'Solver', 'daessc', 'StopTime', num2str(tu(end)), 'MaxStep', '0.05');
mws = get_param(mdl, 'ModelWorkspace');
assignin(mws, 'x_ts', x_ts); assignin(mws, 'tilt_ts', tilt_ts);

add_block('sm_lib/Frames and Transforms/World Frame', [mdl '/World'], 'Position', [20 300 60 340]);
add_block('sm_lib/Utilities/Mechanism Configuration', [mdl '/Mechanism'], 'Position', [20 200 60 240], ...
    'UniformGravity', 'None');
add_block('nesl_utility/Solver Configuration', [mdl '/Solver'], 'Position', [20 400 60 440]);
W = port(mdl, 'World', 'R', 1);
pc(mdl, port(mdl, 'Mechanism', 'R', 1), W);
pc(mdl, port(mdl, 'Solver', 'R', 1), W);
row = 0;
bx = P.geo.bed_x_cm; by = P.geo.bed_y_cm;
grey = [0.6 0.6 0.6];

% ---------------- static scene ----------------
brick(mdl, 'tray', W, [bx/2 by/2 -6], [bx by 12], [0.8 0.8 0.8], 0.15);
brick(mdl, 'water', W, [bx/2 by/2 -P.water.level_below_rail_cm], [bx by 0.1], [0.3 0.55 0.95], 0.45);
brick(mdl, 'water_sensor', W, [bx-2.5 2.5 0.75], [3 3 1.5], [0.2 0.2 0.2], 1);
ry = linspace(3, by - 3, 5);
for i = 1:5
    brick(mdl, sprintf('pot_rail_%d', i), W, [bx/2 ry(i) -0.3], [bx 1.2 0.6], [0.6 0.45 0.3], 1);
end
r = max(h / 3, 1);
k = 0;
for y = ry(2:2:end)
    for xp = 8:11:bx - 4
        k = k + 1;
        brick(mdl, sprintf('pot_%d', k), W, [xp y -1], [3 3 2], [0.55 0.35 0.2], 1);
        brick(mdl, sprintf('stem_%d', k), W, [xp y (h - r) / 2], [0.4 0.4 max(h - r, 0.1)], [0.2 0.5 0.2], 1);
        sphere_(mdl, sprintf('plant_%d', k), W, [xp y h - r], r * 1.2, [0.25 0.65 0.25], 0.9);
    end
end
brick(mdl, 'plant_top_plane', W, [bx/2 by/2 h], [bx by 0.05], [0.3 0.75 0.3], 0.08);
zt = zl + 4;                            % upper frame
for cx = [0 bx]
    for cy = [0 by]
        brick(mdl, sprintf('post_%g_%g', cx, cy), W, [cx cy (zt - 12) / 2], [2 2 zt + 12], grey, 1);
    end
end
brick(mdl, 'frame_front', W, [bx/2 0 zt], [bx 2 2], grey, 1);
brick(mdl, 'frame_back', W, [bx/2 by zt], [bx 2 2], grey, 1);
brick(mdl, 'frame_left', W, [0 by/2 zt], [2 by 2], grey, 1);
brick(mdl, 'frame_right', W, [bx by/2 zt], [2 by 2], grey, 1);
brick(mdl, 'rail', W, [bx/2 P.geo.bar_y_cm(2) zl + 3], [bx 2 1], [0.35 0.35 0.4], 1);
brick(mdl, 'LED_2_fixed', W, [bx/2 P.geo.bar_y_cm(2) zb], [bx P.geo.bar_width_cm P.geo.bar_thickness_cm], [1 0.9 0.4], 1);

% ---------------- LED bars 1 and 3 on revolute joints about x ----------------
% joint base frame: at the bar centre, z axis rotated onto world +x (rotation +90 deg about y);
% follower axes: x = world -z, y = world y, z = world x. Positive angle turns the lit face to +y.
add_block('simulink/Sources/From Workspace', [mdl '/tilt_cmd'], 'VariableName', 'tilt_ts', 'Position', [100 20 180 50]);
add_block('simulink/Math Operations/Gain', [mdl '/mirror'], 'Gain', '-1', 'Position', [220 60 260 90]);
add_line(mdl, 'tilt_cmd/1', 'mirror/1');
sgn = {'tilt_cmd/1', 'mirror/1'};
for k = 1:2
    yb = P.geo.bar_y_cm(2 * k - 1);
    nm = sprintf('LED_%d', 2 * k - 1);
    T = xform(mdl, [nm '_axis'], W, [bx/2 yb zb], '+Y', 90);
    J = [mdl '/' nm '_joint'];
    add_block('sm_lib/Joints/Revolute Joint', J, 'Position', pos(), ...
        'MotionActuationMode', 'InputMotion', 'TorqueActuationMode', 'ComputedTorque');
    pc(mdl, T, port(mdl, [nm '_joint'], 'L', 1));
    cv = [mdl '/' nm '_ps'];
    add_block('nesl_utility/Simulink-PS Converter', cv, 'Position', pos(), 'Unit', 'deg', ...
        'FilteringAndDerivatives', 'filter', 'SimscapeFilterOrder', '2', 'InputFilterTimeConstant', '0.05');
    add_line(mdl, sgn{k}, [nm '_ps/1']);
    pc(mdl, port(mdl, [nm '_ps'], 'R', 1), joint_input(mdl, [nm '_joint']));
    brick(mdl, [nm '_bar'], port(mdl, [nm '_joint'], 'R', 1), [0 0 0], ...
        [P.geo.bar_thickness_cm P.geo.bar_width_cm bx], [1 0.9 0.4], 1);
end

% ---------------- carriage on a prismatic joint along x ----------------
zc = zl + 1.75;
T = xform(mdl, 'carriage_axis', W, [0 P.geo.bar_y_cm(2) zc], '+Y', 90);
add_block('sm_lib/Joints/Prismatic Joint', [mdl '/carriage_joint'], 'Position', pos(), ...
    'MotionActuationMode', 'InputMotion', 'TorqueActuationMode', 'ComputedTorque');
pc(mdl, T, port(mdl, 'carriage_joint', 'L', 1));
add_block('simulink/Sources/From Workspace', [mdl '/x_cmd'], 'VariableName', 'x_ts', 'Position', [100 120 180 150]);
add_block('nesl_utility/Simulink-PS Converter', [mdl '/carriage_ps'], 'Position', pos(), 'Unit', 'cm', ...
    'FilteringAndDerivatives', 'filter', 'SimscapeFilterOrder', '2', 'InputFilterTimeConstant', '0.02');
add_line(mdl, 'x_cmd/1', 'carriage_ps/1');
pc(mdl, port(mdl, 'carriage_ps', 'R', 1), joint_input(mdl, 'carriage_joint'));
F = port(mdl, 'carriage_joint', 'R', 1);
% follower axes: x = world -z, y = world y, z = world x
brick(mdl, 'carriage', F, [0 0 0], [1.5 b.s_y_cm + 3 P.motion.carriage_w_x_cm], [0.25 0.25 0.3], 1);
cols = [0.95 0.55 0.1; 0.15 0.45 0.9];
off = [-b.s_y_cm b.s_y_cm] / 2;
for c = 1:2
    brick(mdl, sprintf('cam%02d', c), F, [1.25 off(c) 0], [1 2 2], cols(c, :), 1);
    brick(mdl, sprintf('cam%02d_footprint', c), F, [zc - h, off(c), 0], [0.05 g.wy_top g.wx_top], cols(c, :), 0.25);
end
add_block('built-in/Note', [mdl '/note'], 'Position', [20 520], 'Text', sprintf([ ...
    'Homefarm B 3D playback (Simscape Multibody, kinematic). Run: %s\n' ...
    'Best within searched ranges: s_y %g cm, dx %g cm, H %g cm, %g shots, LED 1/3 tilt %g deg.\n' ...
    'Motion = Simulink log of homefarm_b_mockup. Simulation, not measurement. Pots/plants illustrative.'], ...
    run_dir, b.s_y_cm, b.dx_cm, b.H_cm, b.shots, b.tilt13_deg));
save_system(mdl, fullfile(here, [mdl '.slx']));
fprintf('saved %s (run %s)\n', fullfile(here, [mdl '.slx']), run_dir);

    function p = pos()
        row = row + 1;
        y0 = 20 + 70 * mod(row, 12); x0 = 320 + 180 * floor(row / 12);
        p = [x0 y0 x0 + 60 y0 + 40];
    end

    function T = xform(mdl, name, base, xyz, axis_, ang)
        blk = [mdl '/' name];
        add_block('sm_lib/Frames and Transforms/Rigid Transform', blk, 'Position', pos(), ...
            'TranslationMethod', 'Cartesian', 'TranslationCartesianOffset', mat2str(xyz), ...
            'TranslationCartesianOffsetUnits', 'cm');
        if ~isempty(axis_)
            set_param(blk, 'RotationMethod', 'StandardAxis', 'RotationStandardAxis', axis_, ...
                'RotationAngle', num2str(ang), 'RotationAngleUnits', 'deg');
        end
        pc(mdl, base, port(mdl, name, 'L', 1));
        T = port(mdl, name, 'R', 1);
    end

    function brick(mdl, name, base, xyz, dims, col, alpha)
        T = xform(mdl, [name '_at'], base, xyz, '', 0);
        blk = [mdl '/' name];
        add_block('sm_lib/Body Elements/Brick Solid', blk, 'Position', pos(), ...
            'BrickDimensions', mat2str(dims), 'BrickDimensionsUnits', 'cm', ...
            'GraphicDiffuseColor', mat2str(col), 'GraphicOpacity', num2str(alpha));
        pc(mdl, T, solid_port(mdl, name));
    end

    function sphere_(mdl, name, base, xyz, rad, col, alpha)
        T = xform(mdl, [name '_at'], base, xyz, '', 0);
        blk = [mdl '/' name];
        add_block('sm_lib/Body Elements/Spherical Solid', blk, 'Position', pos(), ...
            'SphereRadius', num2str(rad), 'SphereRadiusUnits', 'cm', ...
            'GraphicDiffuseColor', mat2str(col), 'GraphicOpacity', num2str(alpha));
        pc(mdl, T, solid_port(mdl, name));
    end
end

% ============================================================================================
function d = latest_run(here)
d = dir(fullfile(here, 'results', '*'));
d = d([d.isdir] & ~startsWith({d.name}, '.'));
d = d(arrayfun(@(e) isfile(fullfile(e.folder, e.name, 'best_run_signals.csv')), d));
if isempty(d), error('build_homefarm_b_3d:norun', 'no finished search run in results/'); end
[~, k] = max([d.datenum]);
d = fullfile(d(k).folder, d(k).name);
end

function hdl = port(mdl, name, side, i)
ph = get_param([mdl '/' name], 'PortHandles');
if side == 'L', hdl = ph.LConn(i); else, hdl = ph.RConn(i); end
end

function hdl = solid_port(mdl, name)
ph = get_param([mdl '/' name], 'PortHandles');
if ~isempty(ph.RConn), hdl = ph.RConn(1); else, hdl = ph.LConn(1); end
end

function hdl = joint_input(mdl, name)
% physical-signal motion input of a joint: the connection port that is neither B nor F
ph = get_param([mdl '/' name], 'PortHandles');
hdl = ph.LConn(end);
if numel(ph.LConn) < 2, hdl = ph.RConn(end); end
end

function pc(mdl, a, b)
add_line(mdl, a, b, 'autorouting', 'smart');
end
