"""Print the OpenAPI schema. The frontend generates its typed client from this output."""

import json

from clearwise.main import create_app

if __name__ == "__main__":
    print(json.dumps(create_app().openapi(), indent=2))
