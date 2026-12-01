from shelf.plugins import Plugin

plugin = Plugin()


@plugin.route("GET", "/ping")
def ping(ctx, request):
    return {"pong": True}


@plugin.route("POST", "/echo")
def echo(ctx, request):
    return {"got": request["json"], "query": request["query"]}
