function error = gardner_error(previous, current, middle)
  % Complex Gardner error, with the specified feedback sign.
  error = sum((previous-current).*middle);
end
