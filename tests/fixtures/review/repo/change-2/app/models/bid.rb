class Bid
  attr_reader :lot, :amount

  def initialize(lot, amount)
    @lot = lot
    @amount = amount
  end

  def accepted?(now)
    lot.open?(now) && amount.positive?
  end
end
