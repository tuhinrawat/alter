Turbo - our local additions on top of stock Strata, kept in place automatically.

What Turbo is: the page add-ons (<Alter>\ui-patch: formatting, charts, Code mode, sidebar, Frontier, Files, Preview,
Turbo button), the web search (Exa) and terminal (shell) tools in every model config, the 2 GB GPU memory reserve, the
page header that lets Preview show local apps, and the terminal / Code mode agent (<Alter>\shell-tool).

How it stays in place: the model switcher (scheduled task "Strata switcher") runs turbo.ensure() every minute. After a
`strata update` it re-applies whatever the update removed, usually within a minute. Config and header repairs take effect
at the next model load (the switcher does not reload the model for you).

The ⚡ Turbo button next to Unload shows the state (green = all in place, amber "Back to Turbo" = something is missing)
and runs a check and repair now. Manual: python -I <Alter>\turbo\turbo.py   Log: <Alter>\turbo\turbo.log
Strata's original files are kept as index.html.pre-richtext and server_parts\engines.py.pre-turbo.
