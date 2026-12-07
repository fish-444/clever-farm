function W = purpose_presets(name)
%PURPOSE_PRESETS Score weights for run_spacing_search, declared before the run.
%   W = purpose_presets('top_height') (default) | 'leaf_detail'
%   Terms (each min-max normalised over the surviving candidates, 1 = best):
%     sigma_z   depth uncertainty at the plant top (main term, lower is better)
%     overlap   along-rail pair overlap at the plant top (higher is better)
%     coverage  mean of y coverage margin and x stereo coverage of the bed (higher is better)
%     time      session time (lower is better)
%   validated = false: weights are a declared choice, not fitted to any measurement.
if nargin < 1, name = 'top_height'; end
switch name
    case 'top_height'      % per-zone plant-top height for LED guidance, 1 cm grading
        W = struct('sigma_z', 0.50, 'overlap', 0.15, 'coverage', 0.20, 'time', 0.15);
    case 'leaf_detail'     % more overlap for leaf-level matching
        W = struct('sigma_z', 0.40, 'overlap', 0.30, 'coverage', 0.20, 'time', 0.10);
    otherwise
        error('purpose_presets:unknown', 'unknown preset %s', name);
end
W.name = name;
W.validated = false;
end
