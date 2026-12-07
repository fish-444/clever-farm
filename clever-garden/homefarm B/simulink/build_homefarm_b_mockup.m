function build_homefarm_b_mockup()
%BUILD_HOMEFARM_B_MOCKUP Build homefarm_b_mockup.slx programmatically (plain Simulink only).
%   Toolboxes on this PC (2026-11-20): MATLAB + Simulink only. Fallbacks used:
%   1-DOF mass-spring-damper carriage (no Simscape Multibody), MATLAB Function state machines
%   (no Stateflow). Workspace variables used by the model:
%     P  numeric parameter struct from hfb_params (parameter bus of every subsystem)
%     R  run struct: s_y, dx, H, n_shots, plan_x (1x8), plan_n, x_home, plan_err (1x8)
%        (see hfb_run_struct)
%   Re-run after editing this file. The model's InitFcn creates P and R if they are missing.
here = fileparts(mfilename('fullpath'));
addpath(here);
mdl = 'homefarm_b_mockup';
if bdIsLoaded(mdl), close_system(mdl, 0); end
new_system(mdl);
set_param(mdl, 'SolverType', 'Fixed-step', 'Solver', 'ode4', 'FixedStep', 'P.motion.dt_s', ...
    'StopTime', 'P.motion.t_max_s', 'SignalLogging', 'on', 'SignalLoggingName', 'logsout', ...
    'ReturnWorkspaceOutputs', 'on', 'AlgebraicLoopMsg', 'error', ...
    'PreLoadFcn', 'addpath(fileparts(get_param(bdroot, ''FileName'')));', ...
    'InitFcn', 'if ~exist(''P'', ''var''), P = hfb_params(); end; if ~exist(''R'', ''var''), R = hfb_run_struct(P); end');
P = hfb_params(); R = hfb_run_struct(P); %#ok<NASGU>
assignin('base', 'P', P); assignin('base', 'R', R);

% ---------------- Scene ----------------
s = mksub(mdl, 'Scene', {}, {'h_plant', 'H'}, [40 40 200 120]);
ad(s, 'simulink/Sources/Clock', 'clk', [30 30 60 60]);
ad(s, 'simulink/Math Operations/Gain', 'growth', [100 30 160 60], 'Gain', 'P.scene.h_plant_rate_cm_s');
ad(s, 'simulink/Sources/Constant', 'h0', [100 90 160 120], 'Value', 'P.scene.h_plant_cm');
ad(s, 'simulink/Math Operations/Sum', 'h', [210 40 240 110], 'Inputs', '++');
ad(s, 'simulink/Sources/Constant', 'lens_above_rail', [210 150 300 180], 'Value', 'R.H + P.scene.h_plant_cm');
ad(s, 'simulink/Math Operations/Sum', 'Hsum', [340 120 370 190], 'Inputs', '+-');
ln(s, 'clk/1', 'growth/1'); ln(s, 'growth/1', 'h/1'); ln(s, 'h0/1', 'h/2');
ln(s, 'h/1', 'h_plant/1'); ln(s, 'lens_above_rail/1', 'Hsum/1'); ln(s, 'h/1', 'Hsum/2'); ln(s, 'Hsum/1', 'H/1');
note(s, 'Plant top h_plant(t) above the pot rail; lens height above rail fixed in a session, so H(t) = lens - h_plant.', [30 220]);

% ---------------- Rail motion (1-DOF) ----------------
s = mksub(mdl, 'Rail motion', {'x_ref', 'v_ref'}, {'x', 'v'}, [460 260 620 340]);
ad(s, 'simulink/Math Operations/Sum', 'ex', [120 30 150 60], 'Inputs', '+-');
ad(s, 'simulink/Math Operations/Sum', 'ev', [120 110 150 140], 'Inputs', '+-');
ad(s, 'simulink/Math Operations/Gain', 'k', [190 30 270 60], 'Gain', '(2*pi*P.motion.f_n_hz)^2');
ad(s, 'simulink/Math Operations/Gain', 'c', [190 110 270 140], 'Gain', '2*P.motion.zeta*2*pi*P.motion.f_n_hz');
ad(s, 'simulink/Math Operations/Sum', 'acc', [310 60 340 110], 'Inputs', '++');
ad(s, 'simulink/Continuous/Integrator', 'int_v', [380 70 410 100], 'InitialCondition', '0');
ad(s, 'simulink/Continuous/Integrator', 'int_x', [450 70 480 100], 'InitialCondition', 'R.x_home');
ln(s, 'x_ref/1', 'ex/1'); ln(s, 'v_ref/1', 'ev/1'); ln(s, 'ex/1', 'k/1'); ln(s, 'ev/1', 'c/1');
ln(s, 'k/1', 'acc/1'); ln(s, 'c/1', 'acc/2'); ln(s, 'acc/1', 'int_v/1'); ln(s, 'int_v/1', 'int_x/1');
ln(s, 'int_x/1', 'x/1'); ln(s, 'int_v/1', 'v/1'); ln(s, 'int_x/1', 'ex/2'); ln(s, 'int_v/1', 'ev/2');
note(s, sprintf(['x'''' = wn^2 (x_ref - x) + 2 zeta wn (v_ref - v). Fallback for Simscape Multibody.\n' ...
    'Rail sag is a static parameter (P.geo.sag_mm) used by Camera geometry.']), [30 200]);

% ---------------- Capture sequencer ----------------
s = mksub(mdl, 'Capture sequencer', {'x', 'v', 'tilt_busy', 'home_ok'}, ...
    {'x_ref', 'v_ref', 'x_tgt', 'capturing', 'cam_id', 'shot_idx', 'phase', 'done'}, [460 40 620 220]);
ad(s, 'simulink/Sources/Clock', 'clk', [30 20 60 50]);
ad(s, 'simulink/Discrete/Unit Delay', 'busy_z', [100 200 140 230], 'SampleTime', 'P.motion.dt_s');
ad(s, 'simulink/Discrete/Unit Delay', 'home_z', [100 260 140 290], 'SampleTime', 'P.motion.dt_s');
mf(s, 'seq', ['function [x_ref, v_ref, x_tgt, capturing, cam_id, shot_idx, phase, done, stop_sim] = seq(t, x, v, busy, home_ok, P, R)\n' ...
    '[x_ref, v_ref, x_tgt, capturing, cam_id, shot_idx, phase, done, stop_sim] = ' ...
    'hfb_sequencer(t, x, v, busy, R.plan_x, R.plan_n, R.x_home, P.motion, R.plan_err, home_ok);\n'], {'P', 'R'}, [200 20 400 260]);
ad(s, 'simulink/Sinks/Stop Simulation', 'stop', [520 290 550 320]);
ln(s, 'clk/1', 'seq/1'); ln(s, 'x/1', 'seq/2'); ln(s, 'v/1', 'seq/3');
ln(s, 'tilt_busy/1', 'busy_z/1'); ln(s, 'busy_z/1', 'seq/4');
ln(s, 'home_ok/1', 'home_z/1'); ln(s, 'home_z/1', 'seq/5');
outs = {'x_ref', 'v_ref', 'x_tgt', 'capturing', 'cam_id', 'shot_idx', 'phase', 'done'};
for i = 1:numel(outs), ln(s, sprintf('seq/%d', i), [outs{i} '/1']); end
ln(s, 'seq/9', 'stop/1');
note(s, sprintf(['Stateflow fallback: state machine in hfb_sequencer.m. Beta plan: (wait bars home) > move > settle > wait tilt idle > cam01 > gap > cam02.\n' ...
    'A interlock: a move starts only while home_ok (bars at home / safe angle).\n' ...
    'P.motion.mode 2 (timed DC, no encoder): constant speed, stop off by R.plan_err, fixed settle wait; mode 1: trapezoid + settle check.']), [30 340]);

% ---------------- Camera geometry ----------------
gout = {'overlap_top', 'disp_top_px', 'scale', 'sigma_z_top', 'sigma_z_rail', 'uncovered_top_cm', ...
    'bar_frac_cam01', 'bar_frac_cam02', 'x_stereo_cov', 'cross_disp_px', 'overlap_top_min', ...
    'disp_pos_sd_px', 'sigma_z_top_timed'};
s = mksub(mdl, 'Camera geometry', {'H', 'h_plant', 'tilt'}, gout, [760 40 920 260]);
mf(s, 'geom', sprintf(['function [%s] = geom(H, h_plant, tilt, P, R)\n' ...
    'g = hfb_geometry(R.s_y, R.dx, H, h_plant, tilt(1), R.n_shots, P.geo);\n' ...
    'overlap_top = g.overlap_top; disp_top_px = g.disp_top_px; scale = g.scale;\n' ...
    'sigma_z_top = g.sigma_z_top; sigma_z_rail = g.sigma_z_rail; uncovered_top_cm = g.uncovered_top_cm;\n' ...
    'bar_frac_cam01 = g.bar_frac(1); bar_frac_cam02 = g.bar_frac(2);\n' ...
    'x_stereo_cov = g.x_stereo_cov; cross_disp_px = g.cross_disp_px;\n' ...
    'overlap_top_min = g.overlap_top_min; disp_pos_sd_px = g.disp_pos_sd_px; sigma_z_top_timed = g.sigma_z_top_timed;\n'], ...
    strjoin(gout, ', ')), ...
    {'P', 'R'}, [150 20 350 300]);
ln(s, 'H/1', 'geom/1'); ln(s, 'h_plant/1', 'geom/2'); ln(s, 'tilt/1', 'geom/3');
for i = 1:numel(gout), ln(s, sprintf('geom/%d', i), [gout{i} '/1']); end
note(s, 'Mirror of the Python formulas (hfb_geometry.m). Evaluated every step; read at capture windows.', [30 330]);

% ---------------- LED tilt ----------------
s = mksub(mdl, 'LED tilt', {'capturing', 'H', 'x', 'phase'}, {'tilt', 'tilt_cmd', 'tilt_busy', 'violations', 'refused', 'at_home'}, [460 400 620 500]);
ad(s, 'simulink/Sources/Clock', 'clk', [30 20 60 50]);
mf(s, 'interlock', ['function [cmd, refused] = interlock(t, H, x, phase, P, R)\n' ...
    '[cmd, refused] = hfb_led_interlock(t, H, x, phase, R.x_home, P);\n'], {'P', 'R'}, [120 30 260 130]);
ad(s, 'simulink/Discontinuities/Saturation', 'limits', [300 40 340 70], ...
    'UpperLimit', 'P.led.tilt_max_deg', 'LowerLimit', 'P.led.tilt_min_deg');
ad(s, 'simulink/Discontinuities/Rate Limiter', 'servo', [380 40 420 70], ...
    'RisingSlewLimit', 'P.led.tilt_rate_deg_s', 'FallingSlewLimit', '-P.led.tilt_rate_deg_s', ...
    'InitialCondition', 'P.led.tilt_init_deg');
mf(s, 'monitor', ['function [busy, violations, at_home] = monitor(angle, cmd, capturing, P)\n' ...
    '[busy, violations, at_home] = hfb_led_monitor(angle, cmd, capturing, P.led);\n'], {'P'}, [470 30 610 130]);
ln(s, 'clk/1', 'interlock/1'); ln(s, 'H/1', 'interlock/2'); ln(s, 'x/1', 'interlock/3'); ln(s, 'phase/1', 'interlock/4');
ln(s, 'interlock/1', 'limits/1'); ln(s, 'limits/1', 'servo/1'); ln(s, 'servo/1', 'monitor/1');
ln(s, 'limits/1', 'monitor/2'); ln(s, 'capturing/1', 'monitor/3');
ln(s, 'servo/1', 'tilt/1'); ln(s, 'limits/1', 'tilt_cmd/1'); ln(s, 'monitor/1', 'tilt_busy/1');
ln(s, 'monitor/2', 'violations/1'); ln(s, 'interlock/2', 'refused/1'); ln(s, 'monitor/3', 'at_home/1');
note(s, sprintf(['Bars 1 and 3 (vector [bar1 bar3]); bar 2 fixed. Command from the homefarm.A grade rule\n' ...
    '(d = H - h_bar). Interlock = homefarm.A rules (owner 2026-11-22): tilt only while parked and the session is done,\n' ...
    'out-of-range requests refused, bars at home whenever the bridge moves; violations must stay 0.\n' ...
    'MG90S servo (owner 2026-11-21): commanded angle, no feedback; rate limit = P.led.tilt_rate_deg_s.\n' ...
    'Servo starts at P.led.tilt_init_deg (default home).']), [30 200]);

% ---------------- Water level ----------------
s = mksub(mdl, 'Water level', {}, {'level_cm', 'alert_low', 'alert_high'}, [40 420 200 500]);
ad(s, 'simulink/Sources/Constant', 'level', [30 20 110 50], 'Value', 'P.water.level_below_rail_cm');
ad(s, 'simulink/Sources/Random Number', 'noise', [30 80 110 110], 'Mean', '0', ...
    'Variance', 'P.water.noise_sd_cm^2', 'Seed', 'P.water.seed', 'SampleTime', 'P.water.sample_s');
ad(s, 'simulink/Sources/Sine Wave', 'ripple', [30 140 110 170], 'Amplitude', 'P.water.ripple_amp_cm', ...
    'Frequency', '2*pi*P.water.ripple_hz', 'SampleTime', 'P.water.sample_s');
ad(s, 'simulink/Math Operations/Sum', 'meas', [160 60 190 130], 'Inputs', '+++');
ad(s, 'simulink/Discrete/Zero-Order Hold', 'zoh', [230 80 260 110], 'SampleTime', 'P.water.sample_s');
ad(s, 'simulink/Sources/Constant', 'low_th', [230 150 310 180], 'Value', 'P.water.alert_low_cm');
ad(s, 'simulink/Sources/Constant', 'high_th', [230 210 310 240], 'Value', 'P.water.alert_high_cm');
ad(s, 'simulink/Logic and Bit Operations/Relational Operator', 'is_low', [360 100 390 160], 'Operator', '>');
ad(s, 'simulink/Logic and Bit Operations/Relational Operator', 'is_high', [360 180 390 240], 'Operator', '<');
ln(s, 'level/1', 'meas/1'); ln(s, 'noise/1', 'meas/2'); ln(s, 'ripple/1', 'meas/3'); ln(s, 'meas/1', 'zoh/1');
ln(s, 'zoh/1', 'level_cm/1'); ln(s, 'zoh/1', 'is_low/1'); ln(s, 'low_th/1', 'is_low/2');
ln(s, 'zoh/1', 'is_high/1'); ln(s, 'high_th/1', 'is_high/2');
ln(s, 'is_low/1', 'alert_low/1'); ln(s, 'is_high/1', 'alert_high/1');
note(s, 'HC-SR04+ fixed at cultivation-surface height, looking down; level below rail = constant + noise + ripple. Not on the carriage.', [30 280]);

% ---------------- top-level wiring and logging ----------------
ln(mdl, 'Capture sequencer/1', 'Rail motion/1'); ln(mdl, 'Capture sequencer/2', 'Rail motion/2');
ln(mdl, 'Rail motion/1', 'Capture sequencer/1'); ln(mdl, 'Rail motion/2', 'Capture sequencer/2');
ln(mdl, 'LED tilt/3', 'Capture sequencer/3');
ln(mdl, 'Capture sequencer/4', 'LED tilt/1'); ln(mdl, 'Scene/2', 'LED tilt/2');
ln(mdl, 'Rail motion/1', 'LED tilt/3'); ln(mdl, 'Capture sequencer/7', 'LED tilt/4');
ln(mdl, 'LED tilt/6', 'Capture sequencer/4');
ln(mdl, 'Scene/2', 'Camera geometry/1'); ln(mdl, 'Scene/1', 'Camera geometry/2'); ln(mdl, 'LED tilt/1', 'Camera geometry/3');
logout(mdl, 'Scene', {'h_plant', 'H'});
logout(mdl, 'Rail motion', {'x', 'v'});
logout(mdl, 'Capture sequencer', {'x_ref', 'v_ref', 'x_tgt', 'capturing', 'cam_id', 'shot_idx', 'phase', 'done'});
logout(mdl, 'Camera geometry', gout);
logout(mdl, 'LED tilt', {'tilt', 'tilt_cmd', 'tilt_busy', 'violations', 'refused', 'at_home'});
logout(mdl, 'Water level', {'level_cm', 'alert_low', 'alert_high'});
note(mdl, sprintf(['Homefarm B virtual mockup (simulation, not measurement). Build: build_homefarm_b_mockup.m.\n' ...
    'Parameters: hfb_params.json -> P; run: hfb_run_struct -> R. Geometry metrics are owned by Python tier1.py;\n' ...
    'the Camera geometry block mirrors them. Light model (phase 2) not built.']), [40 560]);
save_system(mdl, fullfile(here, [mdl '.slx']));
close_system(mdl, 0);
fprintf('saved %s\n', fullfile(here, [mdl '.slx']));
end

% ============================================================================================
function s = mksub(parent, name, ins, outs, pos)
s = [parent '/' name];
add_block('built-in/Subsystem', s, 'Position', pos);
for i = 1:numel(ins)
    add_block('built-in/Inport', [s '/' ins{i}], 'Position', [-120 40 + 60 * i -90 54 + 60 * i]);
end
for i = 1:numel(outs)
    add_block('built-in/Outport', [s '/' outs{i}], 'Position', [700 40 + 50 * i 730 54 + 50 * i]);
end
end

function ad(sys, lib, name, pos, varargin)
add_block(lib, [sys '/' name], 'Position', pos, varargin{:});
end

function ln(sys, a, b)
add_line(sys, a, b, 'autorouting', 'smart');
end

function mf(sys, name, script, params, pos)
b = [sys '/' name];
add_block('simulink/User-Defined Functions/MATLAB Function', b, 'Position', pos);
cfg = get_param(b, 'MATLABFunctionConfiguration');
cfg.FunctionScript = sprintf(script);
ch = find(sfroot, '-isa', 'Stateflow.EMChart', 'Path', b);
set_param(b, 'SystemSampleTime', 'P.motion.dt_s');
for i = 1:numel(params)
    d = find(ch, '-isa', 'Stateflow.Data', 'Name', params{i});
    d.Scope = 'Parameter';
end
end

function note(sys, txt, xy)
add_block('built-in/Note', [sys '/note'], 'Position', xy, 'Text', txt);
end

function logout(mdl, sub, names)
ph = get_param([mdl '/' sub], 'PortHandles');
for i = 1:numel(names)
    set_param(ph.Outport(i), 'DataLogging', 'on', 'DataLoggingNameMode', 'Custom', ...
        'DataLoggingName', names{i});
end
end
