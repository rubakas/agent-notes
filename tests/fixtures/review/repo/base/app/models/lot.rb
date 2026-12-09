class Lot
  attr_reader :closes_at

  def initialize(closes_at)
    @closes_at = closes_at
  end

  def open?(now)
    now < closes_at
  end
end
