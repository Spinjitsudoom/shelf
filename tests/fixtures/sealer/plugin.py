from shelf.plugins import Plugin

plugin = Plugin()


@plugin.route("GET", "/ping")
def ping(ctx, request):
    return {"pong": True}


@plugin.panel(on="album", title="Sealer panel")
def album_panel(ctx, item):
    return {"page": "panel.html"}


plugin.sidebar("Sealer side", "probe.html")


@plugin.route("POST", "/echo")
def echo(ctx, request):
    return {"got": request["json"], "query": request["query"]}
