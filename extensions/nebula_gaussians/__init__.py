from . import assets, export, proxy

modules = (proxy, export, assets)


def register():
	for m in modules:
		m.register()


def unregister():
	for m in reversed(modules):
		m.unregister()
