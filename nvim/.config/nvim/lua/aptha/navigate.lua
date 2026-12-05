-- ctrl+h/j/k/l across nvim splits, herdr panes, and tmux panes.
-- Vendored from paulbkim-dev/vim-herdr-navigation editor/nvim.lua (herdr side: herdr plugin).
local M = {}

local wincmds = { left = "h", down = "j", up = "k", right = "l" }
local tmux = { left = "Left", down = "Down", up = "Up", right = "Right" }

function M.nav(dir)
    local prev = vim.api.nvim_get_current_win()
    vim.cmd("wincmd " .. wincmds[dir])
    if vim.api.nvim_get_current_win() ~= prev then return end

    -- At a split edge: hand off to the surrounding multiplexer.
    if vim.env.HERDR_PANE_ID and vim.env.HERDR_PANE_ID ~= "" then
        local herdr = vim.env.HERDR_BIN_PATH
        if herdr == nil or herdr == "" or vim.fn.executable(herdr) == 0 then herdr = "herdr" end
        -- Target our own pane: --current is the server's globally focused pane.
        vim.fn.system({ herdr, "pane", "focus", "--direction", dir, "--pane", vim.env.HERDR_PANE_ID })
    elseif vim.env.TMUX and vim.env.TMUX ~= "" then
        pcall(vim.cmd, "TmuxNavigate" .. tmux[dir])
    end
end

function M.map(lhs, dir, opts)
    vim.keymap.set("n", lhs, function() M.nav(dir) end,
        vim.tbl_extend("force", { silent = true, noremap = true, desc = "Navigate " .. dir }, opts or {}))
end

return M
