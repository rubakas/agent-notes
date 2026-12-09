class Lot
  attr_reader :closes_at, :extended_until

  def initialize(closes_at, extended_until = nil)
    @closes_at = closes_at
    @extended_until = extended_until
  end

  def open?(now)
    now < (extended_until || closes_at)
  end
end
