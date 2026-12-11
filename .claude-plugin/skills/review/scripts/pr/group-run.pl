#!/usr/bin/env perl
# Runs one command in a process group of its own, with a time limit. Used by run-checks.sh.
#
#   group-run.pl <pgid-file|""> <timeout-seconds> <dir> <command> [<arg>...]
#
# The process becomes a session (and group) leader first, so the command and everything it starts share one group
# that run-checks.sh can signal as a whole, and writes its group id to <pgid-file> (when given) before anything runs:
# the lock names that group, so a suite that outlives run-checks.sh is still known to be running. When the command
# runs longer than <timeout-seconds> the group gets TERM, and KILL five seconds later; the exit status is then 124.
# Otherwise the exit status is the command's (128 + n for a signal n). It keeps running, and keeps the limit, if
# run-checks.sh itself is killed.
use strict;
use warnings;
use POSIX ();

my ($pgid_file, $timeout, $dir, @cmd) = @ARGV;
die "usage: group-run.pl <pgid-file|\"\"> <timeout-seconds> <dir> <command> [<arg>...]\n" unless @cmd && defined $timeout && $timeout =~ /^\d+$/;

POSIX::setsid() or die "setsid: $!\n";
if (defined $pgid_file && $pgid_file ne "") {
  if (open(my $fh, ">", $pgid_file)) {
    print {$fh} "$$\n";
    close($fh);
  }
}
chdir($dir) or die "chdir $dir: $!\n";

my $pid = fork();
die "fork: $!\n" unless defined $pid;
if ($pid == 0) {
  open(STDIN, "<", "/dev/null");
  exec(@cmd) or exit 127;
}

# This process survives a TERM sent to the group (the handler is reset by exec in the child); it only reports the status.
my $timed_out = 0;
$SIG{TERM} = sub { };
$SIG{ALRM} = sub {
  if ($timed_out) {
    kill('KILL', -$$);
  } else {
    $timed_out = 1;
    kill('TERM', -$$);
    alarm(5);
  }
};
alarm($timeout) if $timeout > 0;

my $status;
while (1) {
  my $got = waitpid($pid, 0);
  if ($got == $pid) {
    $status = $?;
    last;
  }
  last if $got == -1 && $! != POSIX::EINTR();
}
alarm(0);
exit(124) if $timed_out;
exit(1) unless defined $status;
exit($status & 127 ? 128 + ($status & 127) : $status >> 8);
