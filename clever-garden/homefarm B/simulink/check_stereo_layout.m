function check_stereo_layout()
% 1) MATLAB metrics == every row of the latest analytic_grid.csv (Python reference).
% 2) The Simulink model output == the MATLAB metrics at its start values.
% 3) Saves preview.png of the figure.
here = fileparts(mfilename('fullpath'));
root = fileparts(here);
addpath(here);
d = dir(fullfile(root, 'runs', '*', 'analytic_grid.csv'));
[~, k] = max([d.datenum]);
T = readtable(fullfile(d(k).folder, d(k).name), 'TextType', 'string');

load_system(fullfile(here, 'stereo_layout.slx'));
P = getVariable(get_param('stereo_layout', 'ModelWorkspace'), 'P');
for i = 1:height(T)
    r = T(i, :);
    m = stereo_layout_metrics(r.frame_above_top_cm, r.plant_height_cm, r.cam_half_offset_x_cm, ...
        r.cam_half_offset_y_cm, r.fov_diag_deg, P);
    assert(abs(m(1) - r.baseline_cm) < 6e-3 && abs(m(2) - r.disp_top_px) < 0.06, 'row %d disparity', i);
    assert(abs(m(4) - r.overlap_bed_ratio_top) < 6e-4 && abs(m(5) - r.overlap_bed_ratio_rail) < 6e-4, 'row %d overlap', i);
    assert(m(8) == (r.status == "pass"), 'row %d status', i);
    if m(3) > 0
        assert(m(3) == r.downscale && abs(m(7) - r.sigma_z_rail_cm) < 6e-4, 'row %d sigma', i);
    end
end
fprintf('csv check ok: %d rows (%s)\n', height(T), d(k).folder);

o = sim('stereo_layout', 'StopTime', '0.2', 'EnablePacing', 'off');
c = @(n) str2double(get_param(['stereo_layout/' n], 'Value'));
want = stereo_layout_metrics(c('frame_above_top_cm'), c('plant_height_cm'), c('cam_half_offset_x_cm'), ...
    c('cam_half_offset_y_cm'), c('fov_diag_deg'), P);
got = o.metrics(end, :);
assert(max(abs(got - want)) < 1e-9, 'model output differs from function');
fprintf('model check ok: %s\n', mat2str(got, 4));
exportgraphics(findobj('Type', 'figure', 'Name', 'Homefarm B stereo layout'), fullfile(here, 'preview.png'));
close_system('stereo_layout', 0);
end
