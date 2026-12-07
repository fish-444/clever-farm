function T = run_all_tests()
%RUN_ALL_TESTS Run S1-S6 and the capture-mode tests T-M1, T-M2, T-M3, T-pose (2026-11-27) and write tests/test_results_<run_id>.csv (old results stay; the
%   2026-11-20 run is test_results.csv / test_results_20261120.csv). pass: 1 pass, 0 fail, NaN pending.
here = fileparts(mfilename('fullpath'));
addpath(fileparts(here));
fns = {@test_S1_geometry_hand, @test_S2_manual_table, @test_S3_python_crosscheck, ...
       @test_S4_settle, @test_S5_interlock, @test_S6_water, ...
       @test_TM1_fixed_footprint, @test_TM2_rail_positions, @test_TM3_height_schedule, @test_Tpose_marker_correction};
rows = cell(numel(fns), 3);
for i = 1:numel(fns)
    try
        r = fns{i}();
    catch ME
        r = struct('id', sprintf('test%d', i), 'pass', 0, 'detail', ['error: ' ME.message]);
    end
    rows(i, :) = {r.id, r.pass, r.detail};
    fprintf('%s  %s  %s\n', r.id, status(r.pass), r.detail);
end
T = cell2table(rows, 'VariableNames', {'id', 'pass', 'detail'});
run_id = datestr(now, 'yyyymmdd_HHMMSS'); %#ok<TNOW1,DATST>
writetable(T, fullfile(here, sprintf('test_results_%s.csv', run_id)));
fprintf('run_id %s\n', run_id);
end

function s = status(p)
if isnan(p), s = 'PENDING'; elseif p, s = 'PASS'; else, s = 'FAIL'; end
end
