"""A text in which whitespace and "#" have a meaning, so that a careless step breaks it."""

LAYOUT = """\
# Setup

Read the settings:

~~~python
def read(path):
    data = load(path)

    if not data:
        raise ValueError(path)


    return data
~~~

Build it:

```make
all:
\tgcc main.c

clean:
\trm -f main
```

```bash
#!/bin/bash
#comment
```

1. Install the package.

   Use version 3.11 or later.

   - Restart the service.

2. Run it.

Or without a fence:

    #!/bin/sh

    exec "$@"

Jane Doe\x20\x20
1 Main Street

#SoftwareEngineering #Testing"""
