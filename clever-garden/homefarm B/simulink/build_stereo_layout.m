function build_stereo_layout()
% Builds stereo_layout.slx from ../spec/spec_form.json and ../config/analytic.json.
% Re-run after either JSON changes. Sliders start at the homefarm.A layout.
here = fileparts(mfilename('fullpath'));
root = fileparts(here);
spec = jsondecode(fileread(fullfile(root, 'spec', 'spec_form.json')));
cfg = jsondecode(fileread(fullfile(root, 'config', 'analytic.json')));
cam = spec.cameras;
res = cam.resolution_px.value(:)';
if ~strcmp(cfg.image_width_along, 'x'), res = fliplr(res); end
min_off_y = spec.space.led_bar_width_cm.value / 2 + cfg.camera_clear_margin_cm;
P = [res, spec.space.bed_x_cm.value, spec.space.bed_y_cm.value, cfg.sigma_d_px, ...
     cfg.num_disparities, cfg.sigma_z_max_cm, min_off_y, cfg.downscales(:)'];
ph = cfg.plant_heights_cm(:)';

% name, start value (homefarm.A layout), slider limits
in = {'frame_above_top_cm',   cam.plate_height_above_plant_top_cm.value, cam.plate_height_above_plant_top_cm.range(:)'
      'plant_height_cm',      max(ph),                                   [min(ph) max(ph)]
      'cam_half_offset_x_cm', cam.cam_half_offset_x_cm.value,            cam.cam_half_offset_x_cm.range(:)'
      'cam_half_offset_y_cm', cam.cam_half_offset_y_cm.value,            cam.cam_half_offset_y_cm.range(:)'
      'fov_diag_deg',         cam.fov_diagonal_nominal_deg.value,        cam.fov_diagonal_nominal_deg.range(:)'};
out = {'baseline_cm', 'disp_top_px', 'downscale', 'overlap_bed_ratio_top', 'overlap_bed_ratio_rail', ...
       'sigma_z_top_cm', 'sigma_z_rail_cm', 'pass'};

mdl = 'stereo_layout';
if bdIsLoaded(mdl), close_system(mdl, 0); end
new_system(mdl);
set_param(mdl, 'SolverType', 'Fixed-step', 'Solver', 'FixedStepDiscrete', 'FixedStep', '0.1', ...
    'StopTime', 'inf', 'EnablePacing', 'on', 'PacingRate', '1', ...
    'PostLoadFcn', 'addpath(fileparts(get_param(bdroot, ''FileName'')));');
assignin(get_param(mdl, 'ModelWorkspace'), 'P', P);

fcn = [mdl '/metrics'];
add_block('simulink/User-Defined Functions/MATLAB Function', fcn, 'Position', [420 60 620 60 + 60 * numel(out)]);
mcfg = get_param(fcn, 'MATLABFunctionConfiguration');
args = strjoin(in(:, 1), ', ');
mcfg.FunctionScript = sprintf([ ...
    'function [%s] = metrics(%s, P)\n' ...
    'coder.extrinsic(''stereo_layout_draw'');\n' ...
    'm = stereo_layout_metrics(%s, P);\n' ...
    'stereo_layout_draw(%s, P, m);\n' ...
    '%s'], strjoin(out, ', '), args, args, args, ...
    strjoin(arrayfun(@(i) sprintf('%s = m(%d);\n', out{i}, i), 1:numel(out), 'UniformOutput', false), ''));

for i = 1:size(in, 1)
    y = 85 * i - 20;
    c = [mdl '/' in{i, 1}];
    add_block('simulink/Sources/Constant', c, 'Value', num2str(in{i, 2}, 6), 'Position', [250 y 330 y + 30]);
    add_line(mdl, [in{i, 1} '/1'], ['metrics/' num2str(i)], 'autorouting', 'on');
    s = [mdl '/slider ' in{i, 1}];
    add_block('simulink_hmi_blocks/Slider', s, 'Position', [30 y - 15 210 y + 45]);
    b = Simulink.HMI.ParamSourceInfo;
    b.BlockPath = Simulink.BlockPath(c);
    b.ParamName = 'Value';
    set_param(s, 'Binding', b, 'Limits', [in{i, 3}(1) -1 in{i, 3}(2)]);  % [min tick max], -1 = auto tick
end
add_block('simulink/Sources/Constant', [mdl '/P'], 'Value', 'P', 'Position', [250 500 330 530]);
add_line(mdl, 'P/1', ['metrics/' num2str(size(in, 1) + 1)], 'autorouting', 'on');
add_block('simulink/Signal Routing/Mux', [mdl '/mux'], 'Inputs', num2str(numel(out)), 'Position', [900 60 905 60 + 60 * numel(out)]);
add_block('simulink/Sinks/To Workspace', [mdl '/log'], 'VariableName', 'metrics', 'SaveFormat', 'Array', ...
    'MaxDataPoints', '10', 'Position', [950 280 1030 310]);
add_line(mdl, 'mux/1', 'log/1');
for i = 1:numel(out)
    y = 60 * i + 15;
    add_block('simulink/Sinks/Display', [mdl '/' out{i}], 'Position', [700 y 820 y + 30]);
    add_line(mdl, ['metrics/' num2str(i)], [out{i} '/1'], 'autorouting', 'on');
    add_line(mdl, ['metrics/' num2str(i)], ['mux/' num2str(i)], 'autorouting', 'on');
end
add_block('built-in/Note', [mdl '/note'], 'Position', [30 570], 'Text', ...
    sprintf(['Press Run, then move the sliders. Cameras sit at plate centre -+ (x, y) half-offsets.\n' ...
    'Closed-form estimate (pinhole, parallel cameras, no occlusion); not a measurement.\n' ...
    'Reference implementation: analytic_search.py. Rebuild with build_stereo_layout after JSON edits.']));
save_system(mdl, fullfile(here, [mdl '.slx']));
close_system(mdl, 0);
end
