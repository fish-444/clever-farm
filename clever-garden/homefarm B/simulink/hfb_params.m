function [P, meta, grid] = hfb_params(json_path)
%HFB_PARAMS Load hfb_params.json into a numeric parameter struct.
%   [P, meta, grid] = hfb_params() reads hfb_params.json next to this file.
%   P.<group>.<name> = value (double row vector), usable as a Simulink
%   parameter bus (numeric fields only). meta is a table of every leaf with
%   unit, status, range, step and source, for reports. grid.<group>.<name> =
%   range(1):step:range(2) for leaves that have both (search and sweep values).
if nargin < 1
    json_path = fullfile(fileparts(mfilename('fullpath')), 'hfb_params.json');
end
raw = jsondecode(fileread(json_path));
groups = fieldnames(raw);
P = struct();
grid = struct();
rows = {};
for g = 1:numel(groups)
    grp = groups{g};
    if ~isstruct(raw.(grp)), continue, end
    names = fieldnames(raw.(grp));
    for k = 1:numel(names)
        leaf = raw.(grp).(names{k});
        P.(grp).(names{k}) = double(leaf.value(:)');
        if numel(leaf.range) == 2 && ~isempty(leaf.step)
            grid.(grp).(names{k}) = leaf.range(1):leaf.step:leaf.range(2);
        end
        rows(end + 1, :) = {grp, names{k}, mat2str(leaf.value(:)'), leaf.unit, leaf.status, ...
            fmt(leaf.range), fmt(leaf.step), leaf.source}; %#ok<AGROW>
    end
end
meta = cell2table(rows, 'VariableNames', ...
    {'group', 'name', 'value', 'unit', 'status', 'range', 'step', 'source'});
end

function s = fmt(v)
if isempty(v), s = '-'; else, s = mat2str(double(v(:)')); end
end
