
# BA_MKP_COMPATIBILITY_GUARD_V3

import importlib
import logging

from cmk.gui.pages import PageEndpoint, page_registry

_REQUIRED_NATIVE = ('ModeMKPManagerPackages', 'ModeMKPManagerUploadPackage', 'make_confirm_delete_link', 'makeuri', 'makeuri_contextless', 'packaging')



# BA_MKP_API_CONTRACT_V4

import inspect

_NATIVE_CONTRACTS = {'ModeMKPManagerPackages': (),
 'ModeMKPManagerPackages.action': (('self', 'POSITIONAL_OR_KEYWORD', True),
                                   ('config', 'POSITIONAL_OR_KEYWORD', True)),
 'ModeMKPManagerUploadPackage': (),
 'make_confirm_delete_link': (('url', 'KEYWORD_ONLY', True),
                              ('title', 'KEYWORD_ONLY', True),
                              ('suffix', 'KEYWORD_ONLY', False),
                              ('message', 'KEYWORD_ONLY', False),
                              ('confirm_button', 'KEYWORD_ONLY', False),
                              ('cancel_button', 'KEYWORD_ONLY', False),
                              ('warning', 'KEYWORD_ONLY', False),
                              ('post_confirm_waiting_text', 'KEYWORD_ONLY', False)),
 'makeuri': (('request', 'POSITIONAL_OR_KEYWORD', True),
             ('addvars', 'POSITIONAL_OR_KEYWORD', True),
             ('filename', 'POSITIONAL_OR_KEYWORD', False),
             ('remove_prefix', 'POSITIONAL_OR_KEYWORD', False),
             ('delvars', 'POSITIONAL_OR_KEYWORD', False)),
 'makeuri_contextless': (('request', 'POSITIONAL_OR_KEYWORD', True),
                         ('vars_', 'POSITIONAL_OR_KEYWORD', True),
                         ('filename', 'POSITIONAL_OR_KEYWORD', False))}


def _signature_contract(obj):

    signature = inspect.signature(obj)

    return tuple(
        (
            parameter.name,
            parameter.kind.name,
            parameter.default
            is inspect.Parameter.empty
        )
        for parameter in signature.parameters.values()
    )


def _verify_native_contracts(native):

    for name, expected in _NATIVE_CONTRACTS.items():

        obj = native

        for part in name.split("."):

            if not hasattr(obj, part):

                raise ImportError(
                    "Required MKP interface unavailable: "
                    + name
                )

            obj = getattr(obj, part)

        if not callable(obj):

            raise ImportError(
                "Required MKP interface is not callable: "
                + name
            )

        try:

            actual = _signature_contract(obj)

        except (ValueError, TypeError) as exc:

            raise ImportError(
                "Cannot verify MKP interface: "
                + name
            ) from exc

        if actual != expected:

            raise ImportError(
                "MKP interface signature changed: "
                + name
            )



def _load_manager():

    native = importlib.import_module(
        "cmk.gui.nonfree.pro.mkp_manager"
    )

    missing = [
        name for name in _REQUIRED_NATIVE
        if not hasattr(native, name)
    ]

    if missing:

        raise ImportError(
            "Required MKP API unavailable: "
            + ", ".join(missing)
        )

    _verify_native_contracts(native)

    module = importlib.import_module(
        "ba_mkp_manager"
    )

    manager = getattr(
        module,
        "PageBAMKPManager"
    )

    return manager()


class _UnavailableManager:

    def page(self, ctx):

        from cmk.gui.exceptions import MKGeneralException

        raise MKGeneralException(
            "MKP Update Manager is unavailable. "
            "The installed Checkmk edition or "
            "version does not provide a verified "
            "compatible interface. "
            "No package action has been performed."
        )


def _manager_endpoint():

    try:

        return _load_manager()

    except Exception as exc:

        logging.getLogger(
            "ba_mkp_manager"
        ).warning(
            "MKP Manager disabled: %s",
            type(exc).__name__
        )

        return _UnavailableManager()


page_registry.register(
    PageEndpoint(
        "ba_mkp_manager",
        _manager_endpoint()
    )
)
