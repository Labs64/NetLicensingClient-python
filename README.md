<a href="https://netlicensing.io"><img src="https://netlicensing.io/img/netlicensing-stage-twitter.jpg" alt="Labs64 NetLicensing"></a>

# NetLicensing Client for Python

Official Python client, built for [Labs64 NetLicensing](https://netlicensing.io).

[![CI](https://github.com/Labs64/NetLicensingClient-python/actions/workflows/netlicensing-python-ci.yml/badge.svg?branch=master)](https://github.com/Labs64/NetLicensingClient-python/actions/workflows/netlicensing-python-ci.yml)
[![PyPI](https://img.shields.io/pypi/v/netlicensing-client)](https://pypi.org/project/netlicensing-client/)
[![Downloads](https://img.shields.io/pypi/dm/netlicensing-client)](https://pypistats.org/packages/netlicensing-client)
[![Python](https://img.shields.io/pypi/pyversions/netlicensing-client)](https://pypi.org/project/netlicensing-client/)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://github.com/Labs64/NetLicensingClient-python/blob/master/LICENSE)
[![Wiki](https://img.shields.io/badge/Documentation-Wiki-AB6543.svg)](https://netlicensing.io/wiki/)

Validate licenses in your application, and manage products, customers and licenses from your backend. Sync and async clients for Python 3.12 or newer.

## Install

```sh
pip install netlicensing-client
```

## Quickstart

Check whether a customer may use your product:

<!-- check -->
```python
from netlicensing import NetLicensingClient

with NetLicensingClient(api_key="YOUR_API_KEY") as client:
    result = client.validate("customer-42", {"productNumber": "P001"})
    module = result.by_product_module("M001")
    print("licensed:", module is not None and module.is_valid())
```

Replace `YOUR_API_KEY` with an [API key](https://netlicensing.io/wiki/security) (use the role `ROLE_APIKEY_LICENSEE` in software you ship), `P001` with your product number and `M001` with your product module number. `customer-42` is your own ID for the customer.

## Documentation

| Read | For |
|---|---|
| [Python guide](https://netlicensing.io/wiki/python-software-licensing) | setup, model parameters, errors, signed responses |
| [Licensing models](https://netlicensing.io/wiki/licensing-models) | Try & Buy, Subscription, Floating, Node-Locked and more |
| [Security](https://netlicensing.io/wiki/security) | API keys and roles |
| [Offline validation](https://netlicensing.io/wiki/offline-license-validation) | keep licensing without a connection |
| [REST API](https://netlicensing.io/wiki/restful-api) | every operation and field |
| [Demo app](https://github.com/Labs64/NetLicensingClient-python/blob/master/demo/README.md) | full lifecycle and signed validation |

Found a bug or missing something? [Open an issue](https://github.com/Labs64/NetLicensingClient-python/issues). Pull requests are welcome.

## License

[Apache License 2.0](https://github.com/Labs64/NetLicensingClient-python/blob/master/LICENSE)
