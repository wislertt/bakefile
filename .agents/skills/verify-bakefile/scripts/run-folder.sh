# sourced by prepare and cleanup: only a new, empty or marked run folder may be deleted from
marker=.verify-bakefile-run

refuse() {
    echo "verify-bakefile: refused, nothing deleted: $1" >&2
    exit 1
}

# sets run to the resolved path of $1, or to nothing when no such folder exists
accept_run_folder() {
    run=
    [ -n "$1" ] || refuse "no run folder given"
    if [ ! -e "$1" ] && [ ! -L "$1" ]; then return 0; fi
    [ -d "$1" ] || refuse "$1 is not a folder"
    run=$(CDPATH='' cd -- "$1" && pwd -P) || refuse "cannot open $1"
    if [ -f "$run/$marker" ]; then return 0; fi
    contents=$(ls -A "$run") || refuse "cannot list $run"
    [ -z "$contents" ] || refuse "$run is not empty and has no $marker file"
}
