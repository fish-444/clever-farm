function [C, steps] = hfb_calib_table(P, n_img_session, n_raises)
%HFB_CALIB_TABLE Calibration needs, effort and re-calibrations of the three capture modes.
%   [C, steps] = hfb_calib_table(P, n_img_session, n_raises)
%   n_img_session  1x3 images per capture session for M1, M2, M3 (survey scan, step-block and colour
%                  steps use whole sessions)
%   n_raises       how often the upper frame is raised over one grow cycle (plant-height steps - 1;
%                  0 for the fixed-frame case)
%   C      table, one row per mode (M1, M2, M3): initial images/actions, per-event cost, expected events,
%          totals over the grow cycle
%   steps  table of the eight homefarm.A calibration steps (docs/calibration.md) x mode:
%          1 = required, 0.5 = reduced or optional check, 0 = not needed
%   Counts come from hfb_params.json group calib (status from_A / assumed / to_measure). The mockup
%   counts one human action per board move or placement; auto-capture and the rail sweep make the images.
%   Re-calibration rules follow homefarm.A docs/calibration.md "When to recalibrate":
%     frame height changed -> short rail check (needs a rail); a knock/refocus -> intrinsics + stereo
%     (+ rail). For M1 (no rail) the doc has no frame-raise rule; assumed: the per-session marker pose
%     absorbs it (to be confirmed with the owner).
K = P.calib;
n_cam = 2;
n_stops = round((P.motion.rail_x_max_cm - P.motion.rail_x_min_cm) / K.rail_step_cm) + 1;

intr_img = n_cam * K.intr_views_per_cam;           intr_act = intr_img;     % board moved once per view
mnt_img = n_cam * K.intr_mounted_views;            mnt_act = mnt_img;
st_img = n_cam * K.stereo_views;                   st_act = K.stereo_views; % both cameras see one view
rail_img = n_stops * K.rail_shots_per_pos * K.rail_dirs * n_cam;  rail_act = 2;   % board flat, hands off
sweep_img = K.rail_sweep_placements * n_stops * n_cam;            sweep_act = K.rail_sweep_placements;
chk_img = K.rail_check_positions * K.rail_shots_per_pos * K.rail_dirs * n_cam;   chk_act = 2;
% eight-step table: 1 required, 0.5 reduced / optional, 0 none
names = ["1 settings lock"; "2 intrinsics (manual views)"; "2b mounted check"; "3 cross-lane stereo"; ...
         "4 rail (timed stops)"; "4b intrinsics rail sweep"; "5 marker survey (once)"; ...
         "6 per-shot marker pose / bundle adjustment"; "7 step-block check"; "8 colour (flat-field, reference, ambient)"];
M1 = [1; 1; 1; 1; 0; 0; 1; 0.5; 1; 1];
M2 = [1; 1; 1; 0.5; 1; 1; 1; 1; 1; 1];
steps = table(names, M1, M2, M2, 'VariableNames', {'step', 'M1', 'M2', 'M3'});

cost = struct('img', zeros(1, 3), 'act', zeros(1, 3));
for m = 1:3
    ns = n_img_session(m);
    img = 0; act = 1;                                     % lock: tape the focus
    img = img + intr_img + mnt_img; act = act + intr_act + mnt_act;
    if m == 1
        img = img + st_img; act = act + st_act;           % cross-lane stereo is the primary pair
        sb = K.stepblock_fixed;
    else
        img = img + mnt_img; act = act + K.intr_mounted_views;   % stereo only as a check
        img = img + rail_img + sweep_img; act = act + rail_act + sweep_act;
        sb = K.stepblock_rail;
    end
    img = img + K.marker_survey_scans * ns; act = act + 1 + K.marker_survey_scans;   % board on the bed
    img = img + sb * ns; act = act + sb;
    img = img + K.colour_actions * ns; act = act + K.colour_actions;
    cost.img(m) = img; cost.act(m) = act;
end
% event costs
knock_img = intr_img + mnt_img + st_img;   knock_act = intr_act + mnt_act + st_act;     % intrinsics + stereo
rail_ev_img = chk_img;                     rail_ev_act = chk_act;
mode = ["M1 fixed"; "M2 rail"; "M3 height-adaptive"];
rule_events = n_raises * [0; 1; 1];                                  % short rail check per raise (needs a rail)
knock_events = n_raises * K.p_knock_per_raise * ones(3, 1);
ev_img = zeros(3, 1); ev_act = zeros(3, 1);
for m = 1:3
    rimg = 0; ract = 0; kimg = knock_img; kact = knock_act;
    if m > 1
        rimg = rail_ev_img; ract = rail_ev_act;
        kimg = kimg + rail_img; kact = kact + rail_act;              % a knock also needs the rail again
    end
    ev_img(m) = rule_events(m) * rimg + knock_events(m) * kimg;
    ev_act(m) = rule_events(m) * ract + knock_events(m) * kact;
end
init_img = cost.img'; init_act = cost.act';
C = table(mode, init_img, init_act, rule_events, knock_events, rule_events + knock_events, ev_img, ev_act, ...
    init_img + ev_img, init_act + ev_act, ...
    'VariableNames', {'mode', 'init_images', 'init_actions', 'recal_rule_events', 'recal_knock_events', ...
    'recal_events', 'recal_images', 'recal_actions', 'cycle_images', 'cycle_actions'});
end
