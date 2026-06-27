#!/usr/bin/env perl
use strict;
use warnings;
use utf8;
use open ':std', ':encoding(UTF-8)';
use Unicode::Unihan;

# Usage: perl trad2simp.pl "繁體字"
# or:    perl trad2simp.pl < input.txt

my $unihan = Unicode::Unihan->new;

sub trad_to_simp {
    my ($text) = @_;
    my $out = '';

    for my $char (split //, $text) {
        if ($char =~ /\p{Han}/) {
            my $simp = $unihan->SimplifiedVariant($char);

            if ($simp) { # not guaranteed to be only one, unfortunatelly
                my ($first) = split /\s+/, $simp;
                if ($first =~ /^U\+([0-9A-Fa-f]+)$/) {
                    $out .= chr(hex($1));
                    next;
                }
            }
        }
        $out .= $char;
    }
    return $out;
}

if (@ARGV) {
    print trad_to_simp(join(' ', @ARGV)), "\n";
} else {
    while (my $line = <STDIN>) {
        chomp $line;
        print trad_to_simp($line), "\n";
    }
}
